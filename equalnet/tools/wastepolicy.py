"""Advisory boundary sweeps for a municipal waste routing policy, as a reference model with a consent guard.

Design proposal. The files named for the real policy (the ALN policy file, policy.rs and the Kani test file) were not inspected, so
this is a model written from the supplied description and not that code. It shows what a sweep over the boundary values looks like, and
that the sweep catches off-by-one mistakes. The rules were supplied for the three thresholds. The precedence among them, the
meaning of the 0.70 and 0.80 scores and the guard are assumptions or design proposals.
Rules. Items are refused when the category is unknown, the mass is negative or not finite, or a score is outside 0 to 1. A host's
implant still in use goes to hold unless the host has shown consent: the consent state is granted, it was granted by self or
selfassisted, and it has a time. A delegate's input, any other state or no record leaves the item on hold. Otherwise a biomedical
score of 0.80 or more goes to biomedical, then a hazard score of 0.70 or more to hazardous, then a biodegradable item of 0.10 kg or
more to compost, and anything else to landfill. The thresholds are inclusive.
Privacy. The implant flag is a yes or no given at handover. Nothing is scanned or inferred, no medical detail is stored, and an item
with no implant needs no consent record. A hold means the item is not destroyed or processed, never that a person is held.
Direction. Hold, then biomedical, hazardous, compost and landfill. A higher score never moves an item to a less protective route.

Usage:
  python wastepolicy.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import itertools
import math
import sys

CATEGORIES = ("biodegradable", "other")
COMPOST_KG, HAZARDOUS, BIOMEDICAL = 0.10, 0.70, 0.80
RANK = {"landfill": 0, "compost": 1, "hazardous": 2, "biomedical": 3}
SELF = {"self", "selfassisted"}
STATES = ("notasked", "requested", "granted", "declined", "withdrawn", "paused", "cannotbeasked", "delegatedinput")


def number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def consent_shown(c) -> bool:
    return isinstance(c, dict) and c.get("state") == "granted" and c.get("grantedby") in SELF and isinstance(c.get("grantedat"), str) and bool(c["grantedat"].strip())


def make_route(compost=COMPOST_KG, hazardous=HAZARDOUS, biomedical=BIOMEDICAL, inclusive=True):
    ge = (lambda a, b: a >= b) if inclusive else (lambda a, b: a > b)

    def route(category, mass_kg, hazard, bio, implant_in_use=False, consent=None):
        if category not in CATEGORIES or not number(mass_kg) or mass_kg < 0 or not number(hazard) or not 0 <= hazard <= 1 or not number(bio) or not 0 <= bio <= 1 or not isinstance(implant_in_use, bool):
            raise ValueError("refused input")
        if implant_in_use and not consent_shown(consent):
            return "hold"
        if ge(bio, biomedical):
            return "biomedical"
        if ge(hazard, hazardous):
            return "hazardous"
        if category == "biodegradable" and ge(mass_kg, compost):
            return "compost"
        return "landfill"
    return route


route = make_route()


def below(x):
    return math.nextafter(x, 0.0)


def above(x, top=math.inf):
    return min(math.nextafter(x, top), top)


def check_boundaries(fn) -> list:
    bad = []

    def want(label, got, expected):
        if got != expected:
            bad.append(f"{label}: got {got}, expected {expected}")

    want("biomedical exactly 0.80", fn("other", 0, 0, 0.80), "biomedical")
    want("biomedical just below 0.80", fn("other", 0, 0, below(0.80)), "landfill")
    want("hazardous exactly 0.70", fn("other", 0, 0.70, 0), "hazardous")
    want("hazardous just below 0.70", fn("other", 0, below(0.70), 0), "landfill")
    want("compost exactly 0.10 kg", fn("biodegradable", 0.10, 0, 0), "compost")
    want("compost just below 0.10 kg", fn("biodegradable", below(0.10), 0, 0), "landfill")
    want("other category at a large mass", fn("other", 50.0, 0, 0), "landfill")
    want("biomedical beats hazardous at both thresholds", fn("biodegradable", 1.0, 0.70, 0.80), "biomedical")
    want("hazardous beats compost at both thresholds", fn("biodegradable", 1.0, 0.70, 0), "hazardous")
    return bad


def sweep_values(t):
    return sorted({0.0, 1.0, t, below(t), below(below(t)), above(t, 1.0), above(above(t, 1.0), 1.0)} | {i / 20 for i in range(21)})


def check_invariants(fn) -> dict:
    hs, bs = sweep_values(HAZARDOUS), sweep_values(BIOMEDICAL)
    masses = [0.0, below(0.10), 0.10, above(0.10), 0.5, 5.0, 1e-9, 1e6]
    n, bad = 0, []
    for cat, m in itertools.product(CATEGORIES, masses):
        for b in bs:
            ranks = []
            for h in hs:
                r = fn(cat, m, h, b)
                n += 1
                if r == "compost" and (h >= HAZARDOUS or b >= BIOMEDICAL):
                    bad.append(("compost took a hazardous or biomedical item", cat, m, h, b))
                if r not in RANK:
                    bad.append(("route outside the four ordinary routes", cat, m, h, b, r))
                ranks.append(RANK.get(r, -1))
            if any(x > y for x, y in zip(ranks, ranks[1:])):
                bad.append(("a higher hazard score moved the item to a less protective route", cat, m, b))
        for h in hs:
            ranks = [RANK.get(fn(cat, m, h, b), -1) for b in bs]
            n += len(bs)
            if any(x > y for x, y in zip(ranks, ranks[1:])):
                bad.append(("a higher biomedical score moved the item to a less protective route", cat, m, h))
    return {"cases": n, "violations": bad}


def check_guard(fn) -> dict:
    t = "2026-12-14T00:00:00Z"
    released = [{"state": "granted", "grantedby": "self", "grantedat": t}, {"state": "granted", "grantedby": "selfassisted", "grantedat": t}]
    held = [None, {}, {"state": "granted", "grantedby": "delegate", "grantedat": t}, {"state": "granted", "grantedby": "self"}, {"state": "granted", "grantedby": "self", "grantedat": " "}]
    held += [{"state": s, "grantedby": "self", "grantedat": t} for s in STATES if s != "granted"]
    n, bad = 0, []
    for cat, m, h, b in itertools.product(CATEGORIES, (0.0, 0.10, 5.0), (0.0, 0.70, 1.0), (0.0, 0.80, 1.0)):
        for c in held:
            n += 1
            if fn(cat, m, h, b, True, c) != "hold":
                bad.append(("an implant in use was routed without self consent", cat, m, h, b, c))
        for c in released:
            n += 1
            if fn(cat, m, h, b, True, c) != fn(cat, m, h, b):
                bad.append(("consent shown did not return the item to ordinary routing", cat, m, h, b))
        n += 1
        if fn(cat, m, h, b, False, None) == "hold":
            bad.append(("an item with no implant was held", cat, m, h, b))
    return {"cases": n, "violations": bad}


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    boundary, inv, guard = check_boundaries(route), check_invariants(route), check_guard(route)
    print(f"cases | boundary 9 named checks | invariants {inv['cases']} | consent guard {guard['cases']}")
    expect("every boundary value gives the expected route, inclusive at the three thresholds", boundary == [], "; ".join(boundary))
    expect("no sweep case breaks totality, the compost exclusion or protective monotonicity", inv["violations"] == [], f"{len(inv['violations'])} violations")
    expect("the consent guard holds every implant in use without self consent, releases it with consent, and never holds an item without an implant", guard["violations"] == [], f"{len(guard['violations'])} violations")
    mutants = {"strict comparison": make_route(inclusive=False), "hazardous at 0.71": make_route(hazardous=0.71), "biomedical at 0.79": make_route(biomedical=0.79), "compost at 0.11 kg": make_route(compost=0.11)}
    for name, fn in mutants.items():
        found = len(check_boundaries(fn))
        expect(f"the boundary checks catch the mutant with {name}", found > 0, f"{found} named checks fail")
    expect("the consent guard checks catch a mutant that accepts a delegate's grant", len(check_guard(_delegate_accepting())["violations"]) > 0)
    bad_inputs = [("nothing", 1, 0, 0), ("other", float("nan"), 0, 0), ("other", float("inf"), 0, 0), ("other", -0.1, 0, 0), ("other", 1, 1.01, 0), ("other", 1, 0, -0.01), ("other", 1, float("nan"), 0), ("other", True, 0, 0)]
    expect("unknown categories, bad masses and scores outside 0 to 1 are refused", all(_raises(lambda a=a: route(*a)) for a in bad_inputs))
    expect("a non-boolean implant flag is refused", _raises(lambda: route("other", 1, 0, 0, "yes")))
    print("problems", results.count(False))
    return 1 if False in results else 0


def _delegate_accepting():
    base = make_route()

    def fn(category, mass_kg, hazard, bio, implant_in_use=False, consent=None):
        if implant_in_use and isinstance(consent, dict) and consent.get("state") == "granted":
            return base(category, mass_kg, hazard, bio, False)
        return base(category, mass_kg, hazard, bio, implant_in_use, consent)
    return fn


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
