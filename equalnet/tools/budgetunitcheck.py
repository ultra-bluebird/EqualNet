"""Advisory unit readings for the protein token and precedence options for the session budget.

Design proposal. It lists what each reading of the supplied values implies and which precedence rules are
possible. It chooses nothing: the unit and the ruling between the two files are the host's. While either is unset
the conversion refuses and no rule is applied, and ordinary assistance is unaffected. A precedence rule decides
only which stated limits apply. It never removes support.

Protein. The supplied reading of 60 as grams gives 150,000 J, which is 2,500 J per gram. The general Atwater factor
for protein is 17 kJ per gram (4.0 kcal per gram), with specific factors from 3.8 to 18.2 kJ per gram, per the FAO
and INFOODS guidance. 1 kcal is 4,184 J. The window is 30,000 J.

Session budgets, as (session seconds, sessions per day, re-evaluation seconds). The guard configuration reads
(3600, 4, 900) and the shard reads (14400, 2, 600). Which file is authoritative is unresolved.

Usage:
  python budgetunitcheck.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import math
import sys

WINDOW_J = 30000.0
VALUE = 60.0
JOULES_PER_KCAL = 4184.0
FACTORS = {
    "grams at the supplied 2,500 J per gram": 2500.0,
    "grams at the general Atwater 17,000 J per gram": 17000.0,
    "grams at the lowest specific Atwater 3,800 J per gram": 3800.0,
    "grams at the highest specific Atwater 18,200 J per gram": 18200.0,
    "tokens of 100 J": 100.0,
    "kilocalories": JOULES_PER_KCAL,
    "kilojoules": 1000.0,
    "joules": 1.0,
}
CONFIG = (3600.0, 4, 900.0)
SHARD = (14400.0, 2, 600.0)


class Unset(Exception):
    pass


def energy_joules(value: float, joules_per_unit) -> float:
    if joules_per_unit is None:
        raise Unset("the unit is not set, so the conversion refuses")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in (value, joules_per_unit)):
        raise ValueError("value and joules per unit must be finite and positive")
    return value * joules_per_unit


def resolve(rule):
    if rule is None:
        raise Unset("no precedence rule is chosen, so both files are held and neither is applied")
    if rule == "configuration":
        return CONFIG
    if rule == "shard":
        return SHARD
    if rule == "most restrictive per parameter":
        return (min(CONFIG[0], SHARD[0]), min(CONFIG[1], SHARD[1]), min(CONFIG[2], SHARD[2]))
    raise ValueError("unknown rule")


def daily_seconds(budget) -> float:
    return budget[0] * budget[1]


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    print("reading of 60 | joules | multiple of the 30,000 J window")
    for name, factor in FACTORS.items():
        joules = energy_joules(VALUE, factor)
        print(f"{name} | {joules:,.0f} | {joules / WINDOW_J:.3g}")
    print(f"a unit of {WINDOW_J / VALUE:.0f} J would make 60 exactly the window")
    print("rule | session s | per day | re-evaluation s | seconds per day | checks per session | checks per day")
    table = {}
    for rule in ("configuration", "shard", "most restrictive per parameter"):
        budget = resolve(rule)
        table[rule] = budget
        print(f"{rule} | {budget[0]:,.0f} | {budget[1]} | {budget[2]:,.0f} | {daily_seconds(budget):,.0f} | {budget[0] / budget[2]:.0f} | {budget[0] / budget[2] * budget[1]:.0f}")
    expect("the supplied reading gives 150,000 J, 5 times the window, and 6,000 J as tokens", energy_joules(60, 2500.0) == 150000 and energy_joules(60, 2500.0) / WINDOW_J == 5 and energy_joules(60, 100.0) == 6000)
    expect("the supplied 2,500 J per gram is below the lowest specific Atwater factor and 15% of the general one", 2500.0 < 3800.0 and abs(2500.0 / 17000.0 - 0.147) < 0.001)
    expect("at the general factor 60 g is about 34 times the window", abs(energy_joules(60, 17000.0) / WINDOW_J - 34) < 1e-9)
    expect("60 kilocalories is 251,040 J", energy_joules(60, JOULES_PER_KCAL) == 251040.0)
    expect("an unset unit refuses and an unset rule applies nothing", _raises(Unset, lambda: energy_joules(60, None)) and _raises(Unset, lambda: resolve(None)))
    expect("the configuration allows 14,400 s a day and the shard 28,800 s, twice as much", daily_seconds(CONFIG) == 14400.0 and daily_seconds(SHARD) == 28800.0)
    expect("the configuration's daily total equals the shard's single session", daily_seconds(CONFIG) == SHARD[0])
    hybrid = table["most restrictive per parameter"]
    expect("the most restrictive rule never exceeds either file but equals neither", all(h <= min(a, b) for h, a, b in zip(hybrid, CONFIG, SHARD)) and hybrid != CONFIG and hybrid != SHARD)
    expect("bad inputs are refused", all(_raises(ValueError, c) for c in (lambda: energy_joules(-1, 100.0), lambda: energy_joules(60, float("nan")), lambda: resolve("newest file"))))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(kind, call) -> bool:
    try:
        call()
    except kind:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
