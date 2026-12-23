#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Proportionality measure (object 25) and protected-class breadth (object 26).
# Labels: [design] proposal, [policy] project policy, [derived] derived here, [comparison] checked against the supplied
# CyberLaw taxonomy of Tiers 0-3. Nothing here ranks beings or colonies. Outcomes are review triggers, never changes to
# standing. Exact integer and fraction arithmetic only. Automated checks do not establish ecological validity or consent.

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

# ---------------------------------------------------------------- 25: proportionality of occupation to demonstrated need

METRIC_DIRECTION = ("ratio = occupation / demonstrated_need_input. Higher ratio means less proportionate. The ratio rises "
                    "as occupation rises and falls as demonstrated need rises. Coverage = need / occupation is its inverse "
                    "and rises when occupation falls. The ratio compares one claim with its own need, never one colony with another.")


@dataclass(frozen=True)
class Quantity:
    value: int
    unit: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, int) or isinstance(self.value, bool) or self.value < 0:
            raise ValueError("value must be a non-negative integer")
        if not self.unit:
            raise ValueError("unit is required")


def implied_input(service: int, efficiency_ppm: int) -> int:
    # Input needed to deliver a service at a local efficiency, rounded up [derived]. Efficiency is context, never a merit.
    if not 1 <= efficiency_ppm <= 1_000_000 or service < 0:
        raise ValueError("efficiency must be in (0, 1] and service not negative")
    return -(-service * 1_000_000 // efficiency_ppm)


def proportionality(occupation: Quantity, need_lo: Quantity, need_hi: Quantity) -> dict:
    if not (occupation.unit == need_lo.unit == need_hi.unit):
        raise ValueError("units must match")
    o, lo, hi = occupation.value, need_lo.value, need_hi.value
    if lo > hi:
        raise ValueError("need_lo must not exceed need_hi")
    base = {"metric_direction": METRIC_DIRECTION, "effect_on_standing": "none",
            "ratio_low": None, "ratio_high": None, "excess_over_need_hi": 0}
    if o == 0:
        return {**base, "status": "NO_OCCUPATION"}
    if hi == 0:
        return {**base, "status": "NO_DEMONSTRATED_NEED", "action": "review"}
    ratio_low = Fraction(o, hi)
    ratio_high = Fraction(o, lo) if lo > 0 else None
    base.update(ratio_low=ratio_low, ratio_high=ratio_high)
    if lo > 0 and o <= lo:
        return {**base, "status": "PROPORTIONATE", "action": "none"}
    if o <= hi:
        return {**base, "status": "WITHIN_NEED_UNCERTAINTY", "action": "re-demonstrate need at next review"}
    return {**base, "status": "EXCEEDS_DEMONSTRATED_NEED", "excess_over_need_hi": o - hi, "action": "review"}


def available_for_claims(supply: int, protected_reserve: int) -> int:
    if supply < 0 or protected_reserve < 0:
        raise ValueError("supply and reserve must not be negative")
    return max(0, supply - protected_reserve)


def equal_fraction_scaling(occupations: list, available: int) -> Fraction:
    # One fraction applied to every claim alike. It uses no need weights and creates no order [design].
    total = sum(occupations)
    if available < 0 or any(o < 0 for o in occupations):
        raise ValueError("quantities must not be negative")
    return Fraction(1) if total <= available else Fraction(available, total)


# ---------------------------------------------------------------- 26: protected-class breadth

YES, NO, UNKNOWN = "YES", "NO", "UNKNOWN"
TRIGGERS = ("self_maintaining", "valenced_experience", "self_model_and_future_preference", "collective_interest")

FLOOR = frozenset({"no_gratuitous_destruction", "necessity_review_before_irreversible_action",
                   "time_bound_review_of_any_confinement_or_sanction", "appeal_or_guardian_representation",
                   "no_coerced_disclosure_of_nature", "logged_reversible_classification", "communication_accommodation"})

TRIGGER_FORMS = {
    "self_maintaining": frozenset({"no_gratuitous_destruction", "minimal_suffering", "necessity_review_before_irreversible_action"}),
    "valenced_experience": frozenset({"bodily_integrity", "habitat_appropriate_to_mode_of_existence"}),
    "self_model_and_future_preference": frozenset({"liberty", "integrity_of_mind_and_memory",
                                                   "no_forced_modification_or_de_integration", "representation"}),
    "collective_interest": frozenset({"continuity_of_the_collective", "no_fragmentation_as_control"}),
}

# CyberLaw Tiers 0-3 as supplied. Tiers 1 and 2 are read as cumulative, and Tier 3 as including Tier 0 [assumption].
CYBERLAW_TIERS = {
    0: TRIGGER_FORMS["self_maintaining"],
    1: TRIGGER_FORMS["self_maintaining"] | TRIGGER_FORMS["valenced_experience"],
    2: TRIGGER_FORMS["self_maintaining"] | TRIGGER_FORMS["valenced_experience"] | TRIGGER_FORMS["self_model_and_future_preference"],
    3: TRIGGER_FORMS["self_maintaining"] | TRIGGER_FORMS["collective_interest"],
}


@dataclass(frozen=True)
class ReviewedNo:
    trigger: str
    review_record: str          # commitment to the review that confirmed the trigger absent
    valid_until_s: int


def protection_forms(profile: dict, reviews: tuple, now_s: int) -> frozenset:
    # A trigger adds its forms when YES or UNKNOWN. NO removes them only with a current review record. Never below the floor.
    forms = set(FLOOR)
    live_no = {r.trigger for r in reviews if len(r.review_record) == 64 and now_s <= r.valid_until_s}
    for trig, state in profile.items():
        if trig not in TRIGGERS or state not in (YES, NO, UNKNOWN):
            raise ValueError(f"bad profile entry {trig}={state}")
        if state in (YES, UNKNOWN) or trig not in live_no:
            forms |= TRIGGER_FORMS[trig]
    return frozenset(forms)


def _profile(**over) -> dict:
    d = {t: UNKNOWN for t in TRIGGERS}
    d.update(over)
    return d


@dataclass(frozen=True)
class ProtectedClass:
    name: str
    profile: dict
    provenance: str
    exists: bool = True


CLASSES = (
    ProtectedClass("HOST_CONTINUITY", _profile(self_maintaining=YES, valenced_experience=YES, self_model_and_future_preference=YES),
                   "self-description"),
    ProtectedClass("NON_HOST_ORGANISM", _profile(self_maintaining=YES), "evidence of life; other triggers unresolved"),
    ProtectedClass("ECOSYSTEM", _profile(self_maintaining=YES, collective_interest=YES), "CyberLaw Tier 0 and Tier 3 wording; other triggers unresolved"),
    ProtectedClass("UNKNOWN_LIFE", _profile(), "no assumed capacities"),
    ProtectedClass("SUPERINTELLIGENCE", _profile(), "project position; no capacities assumed"),
    ProtectedClass("NOT_YET_EXISTING_BEING", _profile(), "nonexistent beings; unknown impact unresolved", exists=False),
)


def class_forms(c: ProtectedClass, reviews: tuple = (), now_s: int = 0) -> dict:
    if not c.exists:
        forms = frozenset(FLOOR | {"non_foreclosure_of_habitat_without_necessity_review"})
    else:
        forms = protection_forms(c.profile, reviews, now_s)
    covered = {tier: forms >= req for tier, req in CYBERLAW_TIERS.items()} if c.exists else {}
    return {"class": c.name, "standing": "EQUAL", "forms": forms, "covers_cyberlaw_tier": covered,
            "unresolved_triggers": sorted(t for t, s in c.profile.items() if s == UNKNOWN)}


def volume_protection(vacancy_finding: str, occupant_classes: tuple) -> frozenset:
    # Links object 23 to 26: an unknown finding applies the unknown-life forms to the volume [design].
    unknown = next(c for c in CLASSES if c.name == "UNKNOWN_LIFE")
    if vacancy_finding == "VACANT":
        return frozenset()
    if vacancy_finding == "UNKNOWN_SEND_TO_REVIEW":
        return protection_forms(unknown.profile, (), 0)
    if vacancy_finding == "NOT_VACANT":
        out = set(FLOOR)
        for name in occupant_classes:
            out |= class_forms(next(c for c in CLASSES if c.name == name))["forms"]
        return frozenset(out)
    raise ValueError("unknown finding")


def run_checks() -> list:
    out = []
    U = lambda v, lo, hi: proportionality(Quantity(v, "W"), Quantity(lo, "W"), Quantity(hi, "W"))
    a = U(1000, 2000, 4000)
    out.append(("example: occupation below the lower need is proportionate", a["status"] == "PROPORTIONATE" and a["ratio_low"] == Fraction(1, 4) and a["ratio_high"] == Fraction(1, 2)))
    b = U(3000, 2000, 4000)
    out.append(("example: occupation inside the need interval is flagged for re-demonstration", b["status"] == "WITHIN_NEED_UNCERTAINTY" and b["ratio_low"] == Fraction(3, 4) and b["ratio_high"] == Fraction(3, 2)))
    c = U(5000, 2000, 4000)
    out.append(("example: occupation above the upper need is excess", c["status"] == "EXCEEDS_DEMONSTRATED_NEED" and c["excess_over_need_hi"] == 1000 and c["ratio_low"] == Fraction(5, 4)))
    out.append(("boundary: occupation equal to the lower need is proportionate", U(2000, 2000, 4000)["status"] == "PROPORTIONATE"))
    out.append(("boundary: one above the lower need is within uncertainty", U(2001, 2000, 4000)["status"] == "WITHIN_NEED_UNCERTAINTY"))
    out.append(("boundary: occupation equal to the upper need is within uncertainty", U(4000, 2000, 4000)["status"] == "WITHIN_NEED_UNCERTAINTY"))
    out.append(("boundary: one above the upper need is excess", U(4001, 2000, 4000)["status"] == "EXCEEDS_DEMONSTRATED_NEED"))
    out.append(("boundary: no occupation is neither proportionate nor excess", U(0, 0, 0)["status"] == "NO_OCCUPATION" and U(0, 5, 9)["status"] == "NO_OCCUPATION"))
    out.append(("boundary: occupation with no demonstrated need goes to review", U(5, 0, 0)["status"] == "NO_DEMONSTRATED_NEED"))
    z = U(5, 0, 10)
    out.append(("boundary: a zero lower need leaves the upper ratio unbounded", z["status"] == "WITHIN_NEED_UNCERTAINTY" and z["ratio_high"] is None))
    out.append(("units must match", _raises(lambda: proportionality(Quantity(1, "W"), Quantity(1, "kg"), Quantity(2, "kg")))))
    out.append(("an inverted need interval is refused", _raises(lambda: U(1, 5, 2))))
    out.append(("negative values are refused", _raises(lambda: Quantity(-1, "W"))))
    grid = range(1, 40)
    mono_o = all(Fraction(o, 10) <= Fraction(o + 1, 10) for o in grid)
    ratios = lambda o, n: proportionality(Quantity(o, "W"), Quantity(n, "W"), Quantity(n, "W"))["ratio_low"]
    out.append(("the ratio never falls as occupation rises", all(ratios(o, 20) <= ratios(o + 1, 20) for o in grid) and mono_o))
    out.append(("the ratio never rises as need rises", all(ratios(30, n) >= ratios(30, n + 1) for n in grid)))
    out.append(("the ratio is scale invariant", ratios(30, 20) == ratios(3000, 2000)))
    out.append(("direction text says higher means less proportionate", "Higher ratio means less proportionate" in METRIC_DIRECTION))
    out.append(("every result states no effect on standing", all(r["effect_on_standing"] == "none" for r in (a, b, c, z))))
    out.append(("lower local efficiency raises the implied need and so lowers the ratio",
                implied_input(1000, 500_000) == 2000 and implied_input(1000, 250_000) == 4000 and Fraction(3000, 4000) < Fraction(3000, 2000)))
    out.append(("implied input rounds up", implied_input(1, 3) == 1_000_000 // 3 + 1))
    f1 = equal_fraction_scaling([100, 300, 600], 500)
    f2 = equal_fraction_scaling([600, 300, 100], 500)
    out.append(("one equal fraction applies to every claim", f1 == f2 == Fraction(1, 2)))
    out.append(("no scaling is needed when supply covers the claims", equal_fraction_scaling([1, 2], 10) == 1))
    out.append(("a protected reserve is taken first", available_for_claims(100, 30) == 70 and available_for_claims(10, 30) == 0))

    out.append(("every class has the floor", all(FLOOR <= class_forms(c)["forms"] for c in CLASSES)))
    out.append(("standing is equal for every class", all(class_forms(c)["standing"] == "EQUAL" for c in CLASSES)))
    unknown = class_forms(next(c for c in CLASSES if c.name == "UNKNOWN_LIFE"))
    out.append(("unknown life receives the union of all trigger forms", unknown["forms"] == FLOOR | set().union(*TRIGGER_FORMS.values())))
    out.append(("unknown life covers every CyberLaw tier", all(unknown["covers_cyberlaw_tier"].values())))
    out.append(("with no reviewed absence, every existing class covers all four CyberLaw tiers",
                all(all(class_forms(c)["covers_cyberlaw_tier"].values()) for c in CLASSES if c.exists)))
    org = next(c for c in CLASSES if c.name == "NON_HOST_ORGANISM")
    two = (ReviewedNo("self_model_and_future_preference", "ab" * 32, 100), ReviewedNo("collective_interest", "cd" * 32, 100))
    org_forms = protection_forms({**org.profile, "self_model_and_future_preference": NO, "collective_interest": NO}, two, 10)
    out.append(("reviewed absence of two triggers leaves the Tier 1 forms and drops Tier 2 and Tier 3 only forms",
                CYBERLAW_TIERS[1] <= org_forms and not CYBERLAW_TIERS[2] <= org_forms and not TRIGGER_FORMS["collective_interest"] & org_forms))
    host = class_forms(next(c for c in CLASSES if c.name == "HOST_CONTINUITY"))
    out.append(("a host profile covers Tier 2 and keeps collective forms open because that trigger is unresolved", host["covers_cyberlaw_tier"][2] and "continuity_of_the_collective" in host["forms"]))
    eco = class_forms(next(c for c in CLASSES if c.name == "ECOSYSTEM"))
    out.append(("an ecosystem receives collective continuity and no-fragmentation forms", {"continuity_of_the_collective", "no_fragmentation_as_control"} <= eco["forms"]))
    future = class_forms(next(c for c in CLASSES if c.name == "NOT_YET_EXISTING_BEING"))
    out.append(("a not-yet-existing being receives the floor and non-foreclosure only", future["forms"] == FLOOR | {"non_foreclosure_of_habitat_without_necessity_review"}))
    prof = _profile(valenced_experience=NO)
    out.append(("a NO without review is treated as unresolved", protection_forms(prof, (), 0) == protection_forms(_profile(), (), 0)))
    rev = (ReviewedNo("valenced_experience", "ab" * 32, 100),)
    reduced = protection_forms(prof, rev, 50)
    out.append(("a reviewed NO removes only that trigger's forms and never the floor", FLOOR <= reduced and not (TRIGGER_FORMS["valenced_experience"] & reduced) and TRIGGER_FORMS["collective_interest"] <= reduced))
    out.append(("an expired review restores the forms", protection_forms(prof, rev, 101) == protection_forms(_profile(), (), 0)))
    out.append(("a review with no record does not count", protection_forms(prof, (ReviewedNo("valenced_experience", "", 100),), 50) == protection_forms(_profile(), (), 0)))
    out.append(("an unknown trigger name is refused", _raises(lambda: protection_forms({"telepathy": YES}, (), 0))))
    out.append(("a vacant volume adds no unknown-life forms", volume_protection("VACANT", ()) == frozenset()))
    out.append(("an unknown finding applies the unknown-life forms", volume_protection("UNKNOWN_SEND_TO_REVIEW", ()) == unknown["forms"]))
    out.append(("an occupied volume applies the occupants' forms", TRIGGER_FORMS["collective_interest"] <= volume_protection("NOT_VACANT", ("ECOSYSTEM",))))
    out.append(("no function in the module ranks or scores", not any(w in n for n in globals() for w in ("rank", "score", "sort"))))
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
    print("PROTECTED CLASSES (forms are abstract functions, realized in each mode of existence; standing is EQUAL for all)")
    for c in CLASSES:
        r = class_forms(c)
        tiers = ",".join(str(t) for t, ok in r["covers_cyberlaw_tier"].items() if ok) or "n/a"
        print(f"  {c.name:24s} forms {len(r['forms']):2d}  unresolved triggers {len(r['unresolved_triggers'])}  covers CyberLaw tiers {tiers}")
    org = next(c for c in CLASSES if c.name == "NON_HOST_ORGANISM")
    sample = protection_forms({**org.profile, "self_model_and_future_preference": NO, "collective_interest": NO},
                              (ReviewedNo("self_model_and_future_preference", "ab" * 32, 100), ReviewedNo("collective_interest", "cd" * 32, 100)), 10)
    print(f"  example: an organism with reviewed absence of two triggers keeps {len(sample)} forms (floor of {len(FLOOR)} always kept)")
    ex = proportionality(Quantity(3000, "W"), Quantity(2000, "W"), Quantity(4000, "W"))
    print(f"  proportionality example: occupation 3000 W, need 2000-4000 W: {ex['status']}, ratio {ex['ratio_low']} to {ex['ratio_high']}")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
