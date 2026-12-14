"""Advisory fairness metric: effective clear deliberation time per node and the disparity between nodes.

Design proposal. The metric describes procedure, never the worth of a node or of the persons it serves, and it is never
a score used to rank or exclude anyone.
Definition. For node n, E_n is the clear time from the moment n holds the proposal to the commit close, counted on the
governance clock that pauses during blackouts. Light travel delays receipt, and a blackout or a node-specific outage on
the link also delays it and removes clear time. The disparity is D = max E_n minus min E_n, in milliseconds, and D divided
by max E_n is a unitless ratio. Lower is fairer, and zero means every node has the same clear time. Two bases are reported
because the choice is a policy decision. Receipt basis: n starts when the proposal reaches n. Official basis: every node
starts at the published start of deliberation, so differences come only from outages.
Reporting. D is reported overall and for each group of nodes, together with each group's smallest and largest E_n. Groups are
never merged into one score, and a gain in one group does not offset a loss in another.
Sensitivity. A node's own clock error moves the commit boundary it sees. Each E_n is shifted by a normal error clipped to the
attestation tolerance, and the mean and 95th percentile of D are reported. D is convex in the shifts, so noise cannot lower
its mean.
Scope. Arrow's result concerns ranked choices among three or more options and does not apply to a yes or no vote. FLP needs
declared timeouts, which the fixed allowance and the windows are. Byzantine tolerance needs 3f + 1 nodes. None is a claim
that this metric proves a vote fair.
The five timelines here are illustrative. Their node outage in the fifth is an assumption, and the blackout in the third is the
supplied illustration, not a derived window. Requires blackoutwindows.py in the same folder.

Usage:
  python fairnessmetric.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import random
import sys

import numpy as np

from blackoutwindows import DAY_MS, MARGIN, PHASES, clear_ms, geometry, jd_of, merge, ms_of, outside, schedule, windows

SEED = 20261213
MOON_MS = 1283
HOUR_MS = 3_600_000


def owlt_ms(date: str, hour: float = 12.0) -> int:
    return round(float(geometry([jd_of(date) + hour / 24.0])[1][0]) * 60000)


def exposure(start: int, blackouts, nodes, basis: str = "receipt") -> dict:
    if basis not in ("receipt", "official") or not nodes or any(owlt < 0 for _, _, owlt, _ in nodes):
        raise ValueError("the basis is receipt or official, there is at least one node and no delay is negative")
    sched = dict(schedule(start, PHASES, blackouts, MARGIN))
    close, official = sched["commit closes"], sched["receipt of proposal"]
    effective = merge(blackouts, MARGIN)
    out = {}
    for name, group, owlt, outages in nodes:
        union = merge(effective + list(outages), 0) if (effective or outages) else []
        begin = outside(start + owlt, union) if basis == "receipt" else outside(official, union)
        out[name] = (group, clear_ms(begin, close, union) if close >= begin else 0)
    return out


def disparity(exposures: dict) -> int:
    values = [v for _, v in exposures.values()]
    return max(values) - min(values)


def ratio(exposures: dict) -> float:
    values = [v for _, v in exposures.values()]
    return (max(values) - min(values)) / max(values) if max(values) else 0.0


def by_group(exposures: dict) -> dict:
    groups = {}
    for group, value in exposures.values():
        groups.setdefault(group, []).append(value)
    return {g: (min(v), max(v), max(v) - min(v)) for g, v in sorted(groups.items())}


def sensitivity(values, sigma_ms: float, tau_ms: float, trials: int, rng) -> tuple:
    if sigma_ms < 0 or tau_ms < 0 or trials < 1 or len(values) < 2:
        raise ValueError("need non-negative sigma and tau, at least one trial and two nodes")
    shifted = np.asarray(values, dtype=float) + np.clip(rng.normal(0.0, sigma_ms, (trials, len(values))), -tau_ms, tau_ms)
    spread = shifted.max(axis=1) - shifted.min(axis=1)
    return float(spread.mean()), float(np.percentile(spread, 95))


def cast(mars_ms: int, surface_outages=()):
    return [("earth", "earth", 0, []), ("moon-base", "earth-moon", MOON_MS, []), ("mars-surface", "mars", mars_ms, list(surface_outages)), ("mars-orbiter", "mars", mars_ms, [])]


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    near, far = owlt_ms("2027-02-10"), owlt_ms("2027-08-20")
    w28 = windows("2028-03-01", "2028-05-01", 2)[0]
    conj28 = (int((w28["start"] - 2440587.5) * DAY_MS), int((w28["end"] - 2440587.5) * DAY_MS))
    late = owlt_ms("2028-03-08")
    five = {
        "near, 2027-02-10": (ms_of(2027, 2, 10, 12), [], cast(near)),
        "far, 2027-08-20": (ms_of(2027, 8, 20, 12), [], cast(far)),
        "far with the supplied 14-day blackout": (ms_of(2027, 8, 20, 12), [(ms_of(2027, 8, 21), ms_of(2027, 9, 4))], cast(far)),
        "2028-03-08 across the derived conjunction": (ms_of(2028, 3, 8, 12), [conj28], cast(late)),
        "far with a 12 hour surface relay outage (assumed)": (ms_of(2027, 8, 20, 12), [], cast(far, [(ms_of(2027, 8, 20, 13), ms_of(2027, 8, 20, 13) + 12 * HOUR_MS)])),
    }
    print("timeline | basis | D seconds | D over largest E | per-group D in seconds (earth, earth-moon, mars)")
    table = {}
    for name, (start, blackouts, nodes) in five.items():
        for basis in ("receipt", "official"):
            ex = exposure(start, blackouts, nodes, basis)
            table[(name, basis)] = ex
            groups = by_group(ex)
            print(f"{name} | {basis} | {disparity(ex) / 1000:.1f} | {ratio(ex):.5f} | " + ", ".join(f"{g} {v[2] / 1000:.1f}" for g, v in groups.items()))
    ex = table[("far, 2027-08-20", "receipt")]
    print("clear deliberation to commit close, far case, receipt basis | node | group | E in hours")
    for node, (group, e) in ex.items():
        print(f"{node} | {group} | {e / HOUR_MS:.4f}")
    rng = np.random.default_rng(SEED)
    print("sensitivity to attestation error, tolerance 0.3 s | timeline and basis | sigma s | mean D seconds | 95th percentile D seconds")
    for key in (("far, 2027-08-20", "receipt"), ("far, 2027-08-20", "official")):
        values = [v for _, v in table[key].values()]
        for sigma in (0.1, 0.3, 1.0):
            mean, p95 = sensitivity(values, sigma * 1000, 300, 20000, rng)
            print(f"{key[0]}, {key[1]} | {sigma} | {mean / 1000:.3f} | {p95 / 1000:.3f}")
    for name in list(five)[:4]:
        expect(f"{name}: with no outage the official basis gives zero disparity", disparity(table[(name, "official")]) == 0)
    expect("with no blackout the receipt-basis disparity is the largest light delay minus the smallest", disparity(table[("far, 2027-08-20", "receipt")]) == far and disparity(table[("near, 2027-02-10", "receipt")]) == near)
    expect("the supplied blackout shifts the schedule and leaves the disparity unchanged", disparity(table[("far with the supplied 14-day blackout", "receipt")]) == far)
    expect("the derived-conjunction timeline has a disparity equal to its Mars light delay", disparity(table[("2028-03-08 across the derived conjunction", "receipt")]) == late)
    outage = table[("far with a 12 hour surface relay outage (assumed)", "official")]
    expect("a 12 hour link outage on one node makes the disparity exactly 12 hours on the official basis", disparity(outage) == 12 * HOUR_MS and outage["mars-surface"][1] < outage["mars-orbiter"][1])
    expect("per-group disparity never exceeds the overall disparity, and the outage shows in the mars group only", all(v[2] <= disparity(outage) for v in by_group(outage).values()) and by_group(outage)["earth"][2] == 0 and by_group(outage)["mars"][2] == 12 * HOUR_MS)
    expect("all five timelines keep every node's clear time positive", all(v > 0 for ex_ in table.values() for _, v in ex_.values()))
    values = [v for _, v in table[("far, 2027-08-20", "receipt")].values()]
    mean, _ = sensitivity(values, 300, 300, 20000, rng)
    expect("noise cannot lower the mean disparity", mean >= disparity(table[("far, 2027-08-20", "receipt")]) - 20)
    flat = [v for _, v in table[("far, 2027-08-20", "official")].values()]
    mean0, p95 = sensitivity(flat, 100, 300, 20000, rng)
    expect("with zero designed disparity, attestation error of 0.1 s alone gives a mean disparity of about a tenth of a second", 80 < mean0 < 300, f"mean {mean0:.0f} ms, 95th percentile {p95:.0f} ms")
    rnd = random.Random(SEED)
    bad = 0
    for _ in range(300):
        vals = [rnd.randrange(1, 10 ** 6) for _ in range(rnd.randrange(2, 8))]
        more = vals + [rnd.randrange(1, 10 ** 6)]
        bad += not (max(more) - min(more) >= max(vals) - min(vals))
    expect("adding a node never lowers the disparity", bad == 0)
    expect("bad inputs are refused", all(_raises(c) for c in (lambda: exposure(0, [], [], "receipt"), lambda: exposure(0, [], cast(-1)), lambda: exposure(0, [], cast(1), "other"), lambda: sensitivity([1], 1, 1, 10, rng), lambda: sensitivity([1, 2], -1, 1, 10, rng))))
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
