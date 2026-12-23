#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Standing-terms grammar (object 21) and three-valued vacancy test (object 23).
# Labels: [design] proposal, [assumption], [policy] project policy. Samples are synthetic, not real treaties.
# Rules enforced here: silence is never consent and never vacancy; lapse carries no penalty; terms can only be
# renewed with protections kept or strengthened; unknown life is never treated as vacant; a positive detection is
# not erased by a later negative survey without a review record. Automated checks do not establish consent,
# legal authority, ecological validity, or authenticity of attestations.

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

YEAR_S = 31557600
LAPSE_ONLY, RENEW_EXPLICIT, RENEW_WITH_REVIEW = "LAPSE_ONLY", "RENEW_EXPLICIT", "RENEW_WITH_REVIEW"
RENEWAL_RULES = (LAPSE_ONLY, RENEW_EXPLICIT, RENEW_WITH_REVIEW)
HEX = set("0123456789abcdef")


def _is_hex32(v) -> bool:
    return isinstance(v, str) and len(v) == 64 and set(v) <= HEX


@dataclass(frozen=True)
class StandingTerms:
    terms_id: int
    subject_commitment: str          # the claimed volume or subject, as a commitment
    published_at_s: int
    valid_from_s: int
    valid_until_s: int
    renewal_rule: str
    renewal_opens_s: int             # earliest time a successor may be filed, so renewal can start before expiry
    dispute_ref: str                 # commitment to the dispute procedure document
    dispute_window_s: int            # disputes sent within this time after publication are timely
    response_horizon_s: int          # time allowed to answer a received dispute before it is marked unresolved
    protections: tuple               # commitments to non-interference and other protections
    supersedes: str = ""             # commitment of the terms this record renews, or empty

    def to_payload(self) -> dict:
        return {"terms_id": self.terms_id, "subject_commitment": self.subject_commitment,
                "published_at_s": self.published_at_s, "valid_from_s": self.valid_from_s,
                "valid_until_s": self.valid_until_s, "renewal_rule": self.renewal_rule,
                "renewal_opens_s": self.renewal_opens_s, "dispute_ref": self.dispute_ref,
                "dispute_window_s": self.dispute_window_s, "response_horizon_s": self.response_horizon_s,
                "protections": sorted(self.protections), "supersedes": self.supersedes}

    def canonical(self) -> bytes:
        return json.dumps(self.to_payload(), sort_keys=True, separators=(",", ":")).encode()

    def commitment(self) -> str:
        return hashlib.sha256(b"terms/v1|" + self.canonical()).hexdigest()


FIELD_TYPES = {"terms_id": "int", "subject_commitment": "hex", "published_at_s": "int", "valid_from_s": "int",
               "valid_until_s": "int", "renewal_rule": "str", "renewal_opens_s": "int", "dispute_ref": "hex",
               "dispute_window_s": "int", "response_horizon_s": "int", "protections": "hexlist", "supersedes": "hex_or_empty"}


def terms_from_dict(d: dict) -> StandingTerms:
    problems = [f"missing {k}" for k in FIELD_TYPES if k not in d] + [f"unknown field {k}" for k in d if k not in FIELD_TYPES]
    if problems:
        raise ValueError("; ".join(problems))
    for k, kind in FIELD_TYPES.items():
        v = d[k]
        ok = ((kind == "int" and isinstance(v, int) and not isinstance(v, bool) and v >= 0) or
              (kind == "hex" and _is_hex32(v)) or (kind == "str" and isinstance(v, str)) or
              (kind == "hexlist" and isinstance(v, list) and all(_is_hex32(x) for x in v)) or
              (kind == "hex_or_empty" and (v == "" or _is_hex32(v))))
        if not ok:
            raise ValueError(f"bad value for {k}")
    return StandingTerms(**{**d, "protections": tuple(d["protections"])})


def validate_terms(t: StandingTerms, min_notice_s: int) -> list:
    p = []
    if t.renewal_rule not in RENEWAL_RULES:
        p.append("renewal_rule must be LAPSE_ONLY, RENEW_EXPLICIT, or RENEW_WITH_REVIEW (no renewal by silence)")
    if t.valid_until_s <= t.valid_from_s:
        p.append("valid_until must be after valid_from")
    if t.valid_from_s - t.published_at_s < min_notice_s:
        p.append("terms must be published at least min_notice_s before they take effect")
    if not t.valid_from_s <= t.renewal_opens_s <= t.valid_until_s:
        p.append("renewal_opens must lie inside the validity interval")
    if t.dispute_window_s < 1 or t.response_horizon_s < 1:
        p.append("dispute window and response horizon must be at least one second")
    if not t.protections:
        p.append("at least one protection reference is required")
    return p


def check_renewal(prev: StandingTerms, nxt: StandingTerms, min_notice_s: int) -> dict:
    problems = validate_terms(nxt, min_notice_s)
    review = []
    if prev.renewal_rule == LAPSE_ONLY:
        problems.append("the previous terms allow no renewal")
    if nxt.supersedes != prev.commitment():
        problems.append("successor does not reference the previous terms")
    if nxt.published_at_s < prev.renewal_opens_s:
        problems.append("successor filed before the renewal window opened")
    if nxt.valid_from_s > prev.valid_until_s:
        problems.append("gap between the terms")
    if not set(prev.protections) <= set(nxt.protections):
        problems.append("protections may not be dropped on renewal")
    if nxt.dispute_window_s < prev.dispute_window_s:
        problems.append("the dispute window may not be shortened on renewal")
    if nxt.subject_commitment != prev.subject_commitment:
        review.append("subject changed: material-change review required")
    if nxt.dispute_ref != prev.dispute_ref:
        review.append("dispute path changed: material-change review required")
    if prev.renewal_rule == RENEW_WITH_REVIEW:
        review.append("previous terms require a review record before renewal takes effect")
    return {"problems": problems, "review_required": review}


@dataclass(frozen=True)
class Dispute:
    dispute_id: int
    filed_at_s: int
    received_at_s: int


@dataclass(frozen=True)
class Response:
    dispute_id: int
    received_at_s: int


def status(t: StandingTerms, now_s: int, disputes: list, responses: list, successor: StandingTerms | None,
           max_known_delay_s: int, min_notice_s: int) -> dict:
    # Everything is judged on information received by now_s. A claim is not called uncontested while a
    # dispute could still be in flight [design].
    flags = []
    if now_s < t.valid_from_s:
        return {"status": "NOT_YET_VALID", "flags": flags}
    answered = {r.dispute_id for r in responses if r.received_at_s <= now_s}
    open_timely, late = [], []
    for d in disputes:
        if d.received_at_s > now_s:
            continue
        timely = d.filed_at_s <= t.published_at_s + t.dispute_window_s
        if d.dispute_id in answered:
            continue
        (open_timely if timely else late).append(d)
    if late:
        flags.append("LATE_DISPUTE_ON_RECORD_SEND_TO_REVIEW")
    if open_timely:
        overdue = any(now_s >= d.received_at_s + t.response_horizon_s for d in open_timely)
        base = "UNRESOLVED_DISPUTE" if overdue else "CONTESTED"
        return {"status": ("EXPIRED_WITH_" if now_s > t.valid_until_s else "") + base, "flags": flags}
    if now_s <= t.valid_until_s:
        if now_s < t.published_at_s + t.dispute_window_s + max_known_delay_s:
            flags.append("DISPUTE_WINDOW_OPEN_OR_IN_FLIGHT")
        return {"status": "VALID", "flags": flags}
    if successor is not None and now_s >= successor.valid_from_s:
        check = check_renewal(t, successor, min_notice_s)
        if not check["problems"] and not check["review_required"]:
            return {"status": "RENEWED", "flags": flags}
        return {"status": "LAPSED_RENEWAL_BLOCKED", "flags": flags + check["problems"] + check["review_required"]}
    return {"status": "LAPSED", "flags": flags + ["lapse carries no penalty; the volume reverts to unknown vacancy"]}


# ---------------------------------------------------------------- three-valued vacancy test

VACANT, NOT_VACANT, UNKNOWN = "VACANT", "NOT_VACANT", "UNKNOWN_SEND_TO_REVIEW"


@dataclass(frozen=True)
class ReviewCriteria:
    min_coverage: float
    max_survey_age_s: int
    min_independent_surveys: int
    required_classes: tuple

    def problems(self) -> list:
        p = []
        if not 0 < self.min_coverage <= 1:
            p.append("min_coverage must be in (0, 1]")
        if self.max_survey_age_s < 1 or self.min_independent_surveys < 2 or not self.required_classes:
            p.append("need a positive survey age limit, at least two independent surveys, and required detection classes")
        return p


@dataclass(frozen=True)
class VolumeEvidence:
    coverage_fraction: float
    survey_age_s: int
    independent_surveys: int
    classes_covered: tuple
    positive_detections: int
    occupant_declared: bool
    positive_retracted_by_review: str     # commitment of a review record, or empty
    unresolved_anomalies: int
    review_attestation: str               # commitment to a residual-unknowns assessment, or empty
    review_valid_until_s: int
    now_s: int


def vacancy_status(ev: VolumeEvidence, crit: ReviewCriteria) -> tuple:
    bad = crit.problems()
    if bad:
        raise ValueError("; ".join(bad))
    positive = (ev.positive_detections > 0 or ev.occupant_declared) and not _is_hex32(ev.positive_retracted_by_review)
    if positive:
        return NOT_VACANT, ["a positive detection or declared occupant stands until a review record retracts it"]
    reasons = []
    if ev.coverage_fraction < crit.min_coverage:
        reasons.append("coverage below the criterion")
    if ev.survey_age_s > crit.max_survey_age_s:
        reasons.append("survey too old")
    if ev.independent_surveys < crit.min_independent_surveys:
        reasons.append("too few independent surveys")
    if not set(crit.required_classes) <= set(ev.classes_covered):
        reasons.append("required detection classes not covered")
    if ev.unresolved_anomalies > 0:
        reasons.append("unresolved anomalies")
    if not _is_hex32(ev.review_attestation) or ev.now_s > ev.review_valid_until_s:
        reasons.append("no current review attestation of residual unknowns")
    return (UNKNOWN, reasons) if reasons else (VACANT, ["all criteria met and a current review attestation is on record"])


def apply_open_dispute(finding: str, has_open_timely_dispute: bool) -> str:
    return UNKNOWN if finding == VACANT and has_open_timely_dispute else finding


def claim_gate(finding: str) -> str:
    return {VACANT: "MAY_PROCEED_UNDER_TERMS", NOT_VACANT: "REFUSED_FOR_THIS_VOLUME", UNKNOWN: "HOLD_FOR_REVIEW"}[finding]


# ---------------------------------------------------------------- checks

H = "ab" * 32
H2 = "cd" * 32


def base_terms(**over) -> StandingTerms:
    d = dict(terms_id=1, subject_commitment=H, published_at_s=0, valid_from_s=10 * YEAR_S, valid_until_s=110 * YEAR_S,
             renewal_rule=RENEW_EXPLICIT, renewal_opens_s=100 * YEAR_S, dispute_ref=H, dispute_window_s=20 * YEAR_S,
             response_horizon_s=400 * YEAR_S, protections=(H, H2), supersedes="")
    d.update(over)
    return StandingTerms(**d)


def run_checks() -> list:
    out = []
    t = base_terms()
    notice = 5 * YEAR_S
    out.append(("a complete synthetic treaty validates", validate_terms(t, notice) == []))
    out.append(("renewal by silence is not a rule", any("no renewal by silence" in p for p in validate_terms(base_terms(renewal_rule="AUTO_RENEW"), notice))))
    out.append(("short notice is refused", any("published at least" in p for p in validate_terms(base_terms(valid_from_s=YEAR_S), notice))))
    out.append(("an empty protection list is refused", any("protection" in p for p in validate_terms(base_terms(protections=()), notice))))
    out.append(("payload is integers, hex, and strings only", all(not isinstance(v, float) for v in t.to_payload().values())))
    out.append(("payload is small", len(t.canonical()) < 1024))
    out.append(("commitment is stable", t.commitment() == base_terms().commitment() and t.commitment() != base_terms(terms_id=2).commitment()))
    out.append(("grammar refuses unknown and missing fields", _raises(lambda: terms_from_dict({**t.to_payload(), "extra": 1})) and _raises(lambda: terms_from_dict({"terms_id": 1}))))
    out.append(("grammar round trips", terms_from_dict(t.to_payload()) == t))

    nxt = base_terms(terms_id=2, published_at_s=101 * YEAR_S, valid_from_s=110 * YEAR_S, valid_until_s=210 * YEAR_S,
                     renewal_opens_s=200 * YEAR_S, supersedes=t.commitment())
    ok = check_renewal(t, nxt, notice)
    out.append(("a faithful renewal passes without review", ok["problems"] == [] and ok["review_required"] == []))
    drop = check_renewal(t, base_terms(terms_id=2, published_at_s=101 * YEAR_S, valid_from_s=110 * YEAR_S, valid_until_s=210 * YEAR_S,
                                       renewal_opens_s=200 * YEAR_S, supersedes=t.commitment(), protections=(H,)), notice)
    out.append(("dropping a protection is refused", any("protections" in p for p in drop["problems"])))
    short = check_renewal(t, base_terms(terms_id=2, published_at_s=101 * YEAR_S, valid_from_s=110 * YEAR_S, valid_until_s=210 * YEAR_S,
                                        renewal_opens_s=200 * YEAR_S, supersedes=t.commitment(), dispute_window_s=YEAR_S), notice)
    out.append(("shortening the dispute window is refused", any("shortened" in p for p in short["problems"])))
    early = check_renewal(t, base_terms(terms_id=2, published_at_s=50 * YEAR_S, valid_from_s=110 * YEAR_S, valid_until_s=210 * YEAR_S,
                                        renewal_opens_s=200 * YEAR_S, supersedes=t.commitment()), notice)
    out.append(("a renewal filed before the window opens is refused", any("before the renewal window" in p for p in early["problems"])))
    gap = check_renewal(t, base_terms(terms_id=2, published_at_s=101 * YEAR_S, valid_from_s=120 * YEAR_S, valid_until_s=220 * YEAR_S,
                                      renewal_opens_s=210 * YEAR_S, supersedes=t.commitment()), notice)
    out.append(("a gap is refused", any("gap" in p for p in gap["problems"])))
    moved = check_renewal(t, base_terms(terms_id=2, published_at_s=101 * YEAR_S, valid_from_s=110 * YEAR_S, valid_until_s=210 * YEAR_S,
                                        renewal_opens_s=200 * YEAR_S, supersedes=t.commitment(), subject_commitment=H2), notice)
    out.append(("a changed subject needs material-change review", any("subject changed" in r for r in moved["review_required"])))
    lapse_only = base_terms(renewal_rule=LAPSE_ONLY)
    out.append(("terms marked lapse-only cannot be renewed", any("no renewal" in p for p in check_renewal(lapse_only, nxt, notice)["problems"])))

    st = lambda now, disputes=(), responses=(), succ=None: status(t, now, list(disputes), list(responses), succ, 4 * YEAR_S, notice)
    out.append(("before the start the terms are not yet valid", st(5 * YEAR_S)["status"] == "NOT_YET_VALID"))
    v = st(30 * YEAR_S)
    out.append(("inside the interval and past the window the terms are valid", v["status"] == "VALID" and v["flags"] == []))
    out.append(("a claim is not called uncontested while a dispute could be in flight",
                "DISPUTE_WINDOW_OPEN_OR_IN_FLIGHT" in st(11 * YEAR_S)["flags"]))
    d1 = Dispute(1, 15 * YEAR_S, 19 * YEAR_S)
    out.append(("a timely received dispute contests the claim", st(30 * YEAR_S, [d1])["status"] == "CONTESTED"))
    out.append(("a dispute not yet received does not", st(16 * YEAR_S, [d1])["status"] == "VALID"))
    out.append(("an unanswered dispute becomes unresolved, not decided", st(19 * YEAR_S + 401 * YEAR_S, [d1])["status"].endswith("UNRESOLVED_DISPUTE")))
    out.append(("an answered dispute clears the contest", st(30 * YEAR_S, [d1], [Response(1, 25 * YEAR_S)])["status"] == "VALID"))
    late = st(60 * YEAR_S, [Dispute(2, 40 * YEAR_S, 45 * YEAR_S)])
    out.append(("a late dispute does not contest but goes to review", late["status"] == "VALID" and "LATE_DISPUTE_ON_RECORD_SEND_TO_REVIEW" in late["flags"]))
    out.append(("an expired term with no renewal lapses with no penalty", st(120 * YEAR_S)["status"] == "LAPSED" and any("no penalty" in f for f in st(120 * YEAR_S)["flags"])))
    out.append(("a faithful successor renews", st(120 * YEAR_S, succ=nxt)["status"] == "RENEWED"))
    out.append(("a successor needing review does not silently renew",
                st(120 * YEAR_S, succ=base_terms(terms_id=2, published_at_s=101 * YEAR_S, valid_from_s=110 * YEAR_S, valid_until_s=210 * YEAR_S,
                                                 renewal_opens_s=200 * YEAR_S, supersedes=t.commitment(), subject_commitment=H2))["status"] == "LAPSED_RENEWAL_BLOCKED"))
    out.append(("an open dispute after expiry stays visible", st(120 * YEAR_S, [d1])["status"].startswith("EXPIRED_WITH_")))

    crit = ReviewCriteria(0.95, 5 * YEAR_S, 2, ("optical", "chemical", "unknown_class_sweep"))
    full = VolumeEvidence(1.0, YEAR_S, 2, ("optical", "chemical", "unknown_class_sweep"), 0, False, "", 0, H, 10 ** 12, 100)
    out.append(("every criterion plus an attestation gives vacant", vacancy_status(full, crit)[0] == VACANT))
    outcomes = {}
    names = ("coverage", "age", "surveys", "classes", "anomaly", "attestation", "positive", "declared")
    for mask in range(256):
        f = {n: bool(mask >> i & 1) for i, n in enumerate(names)}
        ev = VolumeEvidence(1.0 if not f["coverage"] else 0.5, 10 * YEAR_S if f["age"] else YEAR_S, 1 if f["surveys"] else 2,
                            ("optical",) if f["classes"] else ("optical", "chemical", "unknown_class_sweep"),
                            1 if f["positive"] else 0, f["declared"], "", 1 if f["anomaly"] else 0,
                            "" if f["attestation"] else H, 10 ** 12, 100)
        outcomes[mask] = vacancy_status(ev, crit)[0]
    out.append(("vacant occurs exactly once in 256 evidence combinations", sum(1 for s in outcomes.values() if s == VACANT) == 1))
    out.append(("any positive or declared occupant is never vacant",
                all(s == NOT_VACANT for m, s in outcomes.items() if m & 0b11000000)))
    out.append(("every missing criterion gives unknown unless a positive exists",
                all(s == UNKNOWN for m, s in outcomes.items() if m & 0b00111111 and not m & 0b11000000)))
    out.append(("adding a flaw never moves toward vacant",
                all(not (outcomes[m] != VACANT and outcomes[m | (1 << i)] == VACANT) for m in outcomes for i in range(8))))
    retracted = VolumeEvidence(1.0, YEAR_S, 2, ("optical", "chemical", "unknown_class_sweep"), 1, False, H2, 0, H, 10 ** 12, 100)
    out.append(("a retraction record lifts the positive and the other criteria then decide", vacancy_status(retracted, crit)[0] == VACANT))
    stale = VolumeEvidence(1.0, YEAR_S, 2, ("optical", "chemical", "unknown_class_sweep"), 0, False, "", 0, H, 50, 100)
    out.append(("an expired attestation reverts the finding to unknown", vacancy_status(stale, crit)[0] == UNKNOWN))
    out.append(("an open dispute turns vacant into unknown", apply_open_dispute(VACANT, True) == UNKNOWN and apply_open_dispute(NOT_VACANT, True) == NOT_VACANT))
    out.append(("the claim gate holds unknown for review", claim_gate(UNKNOWN) == "HOLD_FOR_REVIEW" and claim_gate(NOT_VACANT) == "REFUSED_FOR_THIS_VOLUME"))
    out.append(("weak criteria are refused", _raises(lambda: vacancy_status(full, ReviewCriteria(0.0, 1, 1, ())))))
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
    t = base_terms()
    print(f"SAMPLE TERMS (synthetic): {len(t.canonical())} bytes canonical; validity {(t.valid_until_s - t.valid_from_s) / YEAR_S:.0f} years; "
          f"dispute window {t.dispute_window_s / YEAR_S:.0f} years; response horizon {t.response_horizon_s / YEAR_S:.0f} years")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
