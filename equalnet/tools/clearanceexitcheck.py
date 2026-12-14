"""Advisory table of candidate meanings of "exit" for clearance, as first-order rates.

Design proposal. It computes the first-order rate each candidate meaning would need and compares it with the
three supplied transit scenarios. It does not choose a meaning. The shards that would say whether the 12 hour,
1e-3 constraint is held at all are not held, so that constraint is unverified. The scenario times are supplied
figures, not checked against a source here. First-order clearance is an assumption: S(t) = exp(-k t).
A meaning that is about a population needs a distribution of rates, which is missing, so it is not computed.

Formulas
  k = ln(1 / remaining) / hours            required rate for a remaining fraction by a time
  mean residence = 1 / k
  half-life = ln 2 / k
  a scenario with time t to a fraction f has k = ln(1 / f) / t

Usage:
  python clearanceexitcheck.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import math
import sys

TARGET = 1e-3
HOURS = 12.0
CAP = 120.0
SCENARIOS = {"fast": 72.0, "central": 247.0, "slow": 416.0}


def rate(remaining: float, hours: float) -> float:
    if not (0 < remaining < 1 and math.isfinite(hours) and hours > 0):
        raise ValueError("remaining must be in (0, 1) and hours finite and positive")
    return math.log(1 / remaining) / hours


def remaining(k: float, hours: float) -> float:
    if not (math.isfinite(k) and k > 0 and math.isfinite(hours) and hours >= 0):
        raise ValueError("k must be finite and positive and hours finite and not negative")
    return math.exp(-k * hours)


DEFINITIONS = (
    ("1e-3 remaining by 12 h", rate(TARGET, HOURS)),
    ("0.05 remaining by 12 h", rate(0.05, HOURS)),
    ("half-life of 12 h", math.log(2) / HOURS),
    ("mean residence of 12 h", 1 / HOURS),
    ("1e-3 remaining within the 120 h cap", rate(TARGET, CAP)),
)


def main() -> int:
    results = []

    def expect(label, ok):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label)

    rates = {name: rate(TARGET, hours) for name, hours in SCENARIOS.items()}
    print("scenario | hours to 1e-3 | k per hour | mean residence h | remaining at 12 h | remaining at 120 h | within 120 h cap")
    for name, hours in SCENARIOS.items():
        k = rates[name]
        print(f"{name} | {hours:.0f} | {k:.5f} | {1 / k:.1f} | {remaining(k, 12):.4f} | {remaining(k, 120):.5f} | {'yes' if remaining(k, CAP) <= TARGET else 'no'}")
    print("meaning | required k per hour | mean residence h | fast | central | slow")
    for label, k in DEFINITIONS:
        print(f"{label} | {k:.5f} | {1 / k:.2f} | " + " | ".join("meets" if rates[n] >= k else "does not meet" for n in SCENARIOS))
    expect("a 12 hour exit to 1e-3 needs 0.5756 per hour and a 1.74 hour mean residence", abs(DEFINITIONS[0][1] - 0.5756) < 1e-4 and abs(1 / DEFINITIONS[0][1] - 1.7373) < 1e-3)
    expect("each scenario rate returns its own hours to 1e-3", all(abs(math.log(1 / TARGET) / rates[n] - SCENARIOS[n]) < 1e-9 for n in SCENARIOS))
    expect("no scenario meets the 12 hour exit to 1e-3", all(rates[n] < DEFINITIONS[0][1] for n in SCENARIOS))
    expect("only the fast scenario is within the 120 h cap to 1e-3", [n for n in SCENARIOS if remaining(rates[n], CAP) <= TARGET] == ["fast"])
    expect("milder meanings need lower rates: half-life, then mean residence, then 0.05 remaining, then 1e-3 remaining", DEFINITIONS[2][1] < DEFINITIONS[3][1] < DEFINITIONS[1][1] < DEFINITIONS[0][1])
    expect("bad inputs are refused", all(_raises(c) for c in (lambda: rate(0, 12), lambda: rate(0.5, 0), lambda: remaining(-1, 5), lambda: remaining(1, float("nan")))))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
