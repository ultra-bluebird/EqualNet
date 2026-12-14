"""Advisory derivation of Mars solar-conjunction windows and a pause-and-shift scheduler for overlapping blackouts.

Design proposal. Nothing here contacts any spacecraft, network or ephemeris service. JPL Horizons could not be reached,
so positions come from the JPL approximate Keplerian elements for the major planets (valid 1800 to 2050), with the
Earth-Moon barycentre standing in for Earth. Light-time correction and aberration are ignored. Accuracy is therefore
checked against agency notices for past conjunctions, not asserted. The elements below were entered from the published
table and are not read from a file.
Geometry. The Sun-Earth-Mars angle is the angle at Earth between the Sun and Mars. A window is the run of time during
which that angle is below a threshold. A threshold is a policy choice that depends on the link, not a constant of nature:
agencies have stopped commanding when the angle is under about 2 degrees, and a wider threshold of 5 degrees gives a much
longer outage.
Scheduler. Every duration is a count of milliseconds. The governance clock runs only outside blackouts. A blackout
(start, end) is extended by a fixed margin to (start, end + margin) and treated as half-open. Overlapping or touching
effective blackouts merge. After a blackout the clock resumes at the effective end. A checkpoint is never placed inside
an effective blackout: one that would land on the start of a blackout moves to its resume time. Input order is irrelevant.

Usage:
  python blackoutwindows.py
Exit codes: 0 every check passed, 1 a check failed, 2 a usage error.
"""
import math
import random
import sys
from datetime import datetime, timedelta, timezone

import numpy as np

ELEMENTS = {
    "earth_moon_barycentre": (1.00000261, 0.00000562, 0.01671123, -0.00004392, -0.00001531, -0.01294668, 100.46457166, 35999.37244981, 102.93768193, 0.32327364, 0.0, 0.0),
    "mars": (1.52371034, 0.00001847, 0.09339410, 0.00007882, 1.84969142, -0.00813131, -4.55343205, 19140.30268499, -23.94362959, 0.44441088, 49.55953891, -0.29257343),
}
AU_LIGHT_S = 149_597_870_700 / 299_792_458
AU_MKM = 149.5978707
SEED = 20261213
DAY_MS = 86_400_000
UTC = timezone.utc


def jd_of(text: str) -> float:
    return 2440587.5 + datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp() / 86400


def utc_of(jd: float) -> str:
    return (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(days=jd - 2440587.5)).strftime("%Y-%m-%d %H:%M")


def heliocentric(body: str, jd) -> np.ndarray:
    a0, da, e0, de, i0, di, l0, dl, w0, dw, o0, do = ELEMENTS[body]
    t = (np.asarray(jd, dtype=float) - 2451545.0) / 36525.0
    a, e = a0 + da * t, e0 + de * t
    inc, big_o = np.radians(i0 + di * t), np.radians(o0 + do * t)
    w = w0 + dw * t
    m = np.radians(((l0 + dl * t - w + 180.0) % 360.0) - 180.0)
    ecc = m + e * np.sin(m)
    for _ in range(12):
        ecc = ecc - (ecc - e * np.sin(ecc) - m) / (1.0 - e * np.cos(ecc))
    xp, yp = a * (np.cos(ecc) - e), a * np.sqrt(1.0 - e * e) * np.sin(ecc)
    om = np.radians(w) - big_o
    x = (np.cos(om) * np.cos(big_o) - np.sin(om) * np.sin(big_o) * np.cos(inc)) * xp + (-np.sin(om) * np.cos(big_o) - np.cos(om) * np.sin(big_o) * np.cos(inc)) * yp
    y = (np.cos(om) * np.sin(big_o) + np.sin(om) * np.cos(big_o) * np.cos(inc)) * xp + (-np.sin(om) * np.sin(big_o) + np.cos(om) * np.cos(big_o) * np.cos(inc)) * yp
    z = (np.sin(om) * np.sin(inc)) * xp + (np.cos(om) * np.sin(inc)) * yp
    return np.stack([x, y, z])


def geometry(jd) -> tuple:
    jd = np.asarray(jd, dtype=float)
    if jd.size and (jd.min() < jd_of("1800-01-01") or jd.max() > jd_of("2050-12-31")):
        raise ValueError("the approximate elements are valid from 1800 to 2050")
    earth, mars = heliocentric("earth_moon_barycentre", jd), heliocentric("mars", jd)
    to_sun, to_mars = -earth, mars - earth
    ds, dm = np.linalg.norm(to_sun, axis=0), np.linalg.norm(to_mars, axis=0)
    angle = np.degrees(np.arccos(np.clip((to_sun * to_mars).sum(axis=0) / (ds * dm), -1.0, 1.0)))
    return angle, dm * AU_LIGHT_S / 60.0, dm


def windows(start: str, stop: str, threshold_deg: float, step_days: float = 1 / 48) -> list:
    if not (0 < threshold_deg < 90) or not (0 < step_days <= 1):
        raise ValueError("the threshold must be between 0 and 90 degrees and the step at most one day")
    j0, j1 = jd_of(start), jd_of(stop)
    if not (0 < j1 - j0 <= 9500):
        raise ValueError("the span must be positive and at most 26 years")
    jd = np.arange(j0, j1, step_days)
    angle, _, _ = geometry(jd)
    flags = (angle < threshold_deg).astype(int)
    edges = np.flatnonzero(np.diff(np.r_[0, flags, 0]))
    return [{"start": jd[s], "end": jd[e - 1], "days": jd[e - 1] - jd[s] + step_days, "min_angle": float(angle[s:e].min()), "at_min": jd[s + int(angle[s:e].argmin())]} for s, e in zip(edges[::2], edges[1::2])]


def merge(blackouts, margin_ms: int) -> list:
    if not isinstance(margin_ms, int) or isinstance(margin_ms, bool) or margin_ms < 0:
        raise ValueError("the margin is a non-negative integer of milliseconds")
    effective = []
    for s, e in blackouts:
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (s, e)) or e <= s:
            raise ValueError("a blackout is a pair of integers with the end after the start")
        effective.append((s, e + margin_ms))
    merged = []
    for s, e in sorted(effective):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def outside(t: int, merged) -> int:
    for s, e in merged:
        if s <= t < e:
            t = e
    return t


def advance(t: int, need: int, merged) -> int:
    t = outside(t, merged)
    remaining = need
    for s, e in merged:
        if e <= t:
            continue
        room = s - t
        if remaining < room:
            return t + remaining
        remaining -= room
        t = e
    return t + remaining


def schedule(start: int, phases, blackouts, margin_ms: int) -> list:
    if any(not isinstance(d, int) or isinstance(d, bool) or d < 0 for _, d in phases) or not isinstance(start, int):
        raise ValueError("start and phase durations are integers of milliseconds, durations not negative")
    merged = merge(blackouts, margin_ms)
    t, out = outside(start, merged), []
    for name, duration in phases:
        t = advance(t, duration, merged)
        out.append((name, t))
    return out


def clear_ms(a: int, b: int, merged) -> int:
    if b < a:
        raise ValueError("b must not be before a")
    return (b - a) - sum(max(0, min(b, e) - max(a, s)) for s, e in merged)


def naive_runs(blackouts, margin_ms: int, size: int) -> list:
    covered = [False] * size
    for s, e in blackouts:
        for i in range(s, min(e + margin_ms, size)):
            covered[i] = True
    runs, i = [], 0
    while i < size:
        if covered[i]:
            j = i
            while j < size and covered[j]:
                j += 1
            runs.append((i, j))
            i = j
        else:
            i += 1
    return runs


def ms_of(year, month, day, hour=0, minute=0) -> int:
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp() * 1000)


def shown(ms: int) -> str:
    return (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=ms)).strftime("%Y-%m-%d %H:%M")


NOTICES = [
    ("2008, within 2 degrees", "2008-10-15", 2, (2008, 11, 29), (2008, 12, 13)),
    ("2008, within 5 degrees", "2008-10-15", 5, (2008, 11, 18), (2008, 12, 24)),
    ("2015 commanding pause", "2015-05-01", 2, (2015, 6, 7), (2015, 6, 21)),
    ("2017 commanding pause", "2017-06-10", 2, (2017, 7, 22), (2017, 8, 1)),
    ("2019 commanding pause", "2019-07-10", 2, (2019, 8, 28), (2019, 9, 7)),
    ("2021 commanding pause", "2021-08-15", 2, (2021, 10, 2), (2021, 10, 16)),
]
PHASES = [("receipt of proposal", 1_800_000), ("deliberation ends", 72 * 3_600_000), ("commit closes", 72 * 3_600_000), ("reveals open", 1_800_000),
          ("reveals close", 24 * 3_600_000), ("tally final", 1_800_000), ("execution", 48 * 3_600_000)]
MARGIN = 1_800_000


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    print("derived windows 2027 to 2035 | threshold | start UTC | end UTC | days | smallest angle")
    derived = {}
    for th in (2, 3, 5):
        derived[th] = windows("2027-01-01", "2036-01-01", th)
        for w in derived[th]:
            print(f"{th} deg | {utc_of(w['start'])} | {utc_of(w['end'])} | {w['days']:.1f} | {w['min_angle']:.2f} deg")
    print("check against agency notices | derived start | derived end | derived days | notice days")
    for label, search, th, (y0, m0, d0), (y1, m1, d1) in NOTICES:
        found = [w for w in windows(search, utc_of(jd_of(search) + 120)[:10], th) if abs(w["at_min"] - jd_of(f"{y0}-{m0:02d}-{d0:02d}")) < 40]
        w = found[0]
        n0, n1 = jd_of(f"{y0}-{m0:02d}-{d0:02d}"), jd_of(f"{y1}-{m1:02d}-{d1:02d}") + 1
        print(f"{label} | {utc_of(w['start'])} | {utc_of(w['end'])} | {w['days']:.1f} | {n1 - n0:.0f}")
        expect(f"{label}: the derived window lies within a day of the notice and its length is within 4 days", w["start"] >= n0 - 1 and w["end"] <= n1 + 1 and abs(w["days"] - (n1 - n0)) <= 4)
    for label, when in (("2026-01-09", "2026-01-09"), ("2028-03-21", "2028-03-21")):
        w = windows(utc_of(jd_of(when) - 30)[:10], utc_of(jd_of(when) + 30)[:10], 5)[0]
        expect(f"the smallest angle falls within 2 days of the conjunction date {label}", abs(w["at_min"] - jd_of(when)) < 2, utc_of(w["at_min"]))
    jd = np.arange(jd_of("2027-01-01"), jd_of("2036-01-01"), 1 / 24)
    angle, lt, dist = geometry(jd)
    print(f"light time 2027 to 2035: {lt.min():.2f} min on {utc_of(jd[lt.argmin()])}, {lt.max():.2f} min on {utc_of(jd[lt.argmax()])}; distance {dist.min() * AU_MKM:.1f} to {dist.max() * AU_MKM:.1f} million km")
    print(f"smallest angle in 2027: {angle[jd < jd_of('2028-01-01')].min():.1f} degrees; light time on 2027-02-10 {geometry(jd_of('2027-02-10'))[1]:.1f} min and on 2027-08-20 {geometry(jd_of('2027-08-20'))[1]:.1f} min")
    expect("there is no 2-degree or 5-degree window in 2027", all(w["start"] > jd_of("2028-01-01") for w in derived[5]) and angle[jd < jd_of("2028-01-01")].min() > 10)
    expect("four conjunctions fall in 2027 to 2035, in 2028, 2030, 2032 and 2034", [utc_of(w["at_min"])[:4] for w in derived[2]] == ["2028", "2030", "2032", "2034"])
    expect("the 2-degree windows last 10 to 17 days and the 5-degree windows 29 to 46 days", all(9.5 < w["days"] < 17.5 for w in derived[2]) and all(29 < w["days"] < 46.5 for w in derived[5]))
    expect("the largest distance is 400.2 million km as in the agency range, within 0.1", abs(dist.max() * AU_MKM - 400.2) < 0.1)
    expect("the smallest light time in the period is about 3.2 minutes, above the all-time 3.0", 3.1 < lt.min() < 3.3)
    expect("an out-of-range date and a bad threshold are refused", all(_raises(c) for c in (lambda: geometry([jd_of("2060-01-01")]), lambda: windows("2027-01-01", "2028-01-01", 0), lambda: windows("2028-01-01", "2027-01-01", 2))))
    start = ms_of(2027, 8, 20, 12)
    plain = schedule(start, PHASES, [], MARGIN)
    cut = schedule(start, PHASES, [(ms_of(2027, 8, 21), ms_of(2027, 9, 4))], MARGIN)
    expected = ["2027-08-20 12:30", "2027-09-06 13:00", "2027-09-09 13:00", "2027-09-09 13:30", "2027-09-10 13:30", "2027-09-10 14:00", "2027-09-12 14:00"]
    expect("a blackout of 14 days reproduces the shifted timeline in the supplied simulation", [shown(t) for _, t in cut] == expected)
    expect("every later checkpoint moves by the blackout length plus the margin, and the earlier one does not", cut[0][1] == plain[0][1] and all(c[1] - p[1] == 14 * DAY_MS + MARGIN for c, p in zip(cut[1:], plain[1:])))
    a, b = (ms_of(2027, 8, 21), ms_of(2027, 8, 25)), (ms_of(2027, 8, 24), ms_of(2027, 9, 4))
    expect("two overlapping blackouts act as their union, in either input order", schedule(start, PHASES, [a, b], MARGIN) == schedule(start, PHASES, [b, a], MARGIN) == cut)
    expect("blackouts that touch act as one", schedule(start, PHASES, [(ms_of(2027, 8, 21), ms_of(2027, 8, 28)), (ms_of(2027, 8, 28), ms_of(2027, 9, 4))], MARGIN) == cut)
    expect("blackouts closer together than the margin merge and the clock resumes after the second", merge([(0, 100), (100 + MARGIN - 1, 150 + MARGIN)], MARGIN) == [(0, 150 + 2 * MARGIN)] and len(merge([(0, 100), (100 + MARGIN + 1, 150 + MARGIN)], MARGIN)) == 2)
    expect("a blackout after the last checkpoint changes nothing", schedule(start, PHASES, [(ms_of(2028, 1, 1), ms_of(2028, 2, 1))], MARGIN) == plain)
    expect("a start inside a blackout moves to its resume time", schedule(ms_of(2027, 8, 22), [("p", 0)], [(ms_of(2027, 8, 21), ms_of(2027, 9, 4))], MARGIN) == [("p", ms_of(2027, 9, 4, 0, 30))])
    expect("a checkpoint that would land on the start of a blackout moves to the resume time", advance(0, 100, merge([(100, 200)], 10)) == 210)
    rng = random.Random(SEED)
    bad = 0
    for _ in range(500):
        blackouts = []
        for _ in range(rng.randrange(0, 5)):
            s = rng.randrange(0, 1000)
            blackouts.append((s, s + rng.randrange(1, 200)))
        margin, begin = rng.randrange(0, 30), rng.randrange(0, 600)
        phases = [(f"p{i}", rng.randrange(0, 300)) for i in range(rng.randrange(1, 6))]
        merged = merge(blackouts, margin)
        shuffled = blackouts[:]
        rng.shuffle(shuffled)
        out = schedule(begin, phases, blackouts, margin)
        previous = outside(begin, merged)
        ok = out == schedule(begin, phases, shuffled, margin) and merged == naive_runs(blackouts, margin, 3000)
        for (_, t), (_, d) in zip(out, phases):
            ok = ok and t >= previous and outside(t, merged) == t and clear_ms(previous, t, merged) == d
            previous = t
        bad += not ok
    expect("500 random cases: order invariance, merging against a cell-by-cell union, no checkpoint inside a blackout, clear time equals each duration", bad == 0, f"{bad} failures")
    expect("bad blackouts and margins are refused", all(_raises(c) for c in (lambda: merge([(5, 5)], 0), lambda: merge([(1, 2)], -1), lambda: merge([(1.5, 3)], 0), lambda: schedule(0, [("p", -1)], [], 0))))
    print("example: the same timeline started 2028-03-01 12:00 against the derived 2-degree window")
    window = derived[2][0]
    example = schedule(ms_of(2028, 3, 1, 12), PHASES, [(int((window["start"] - 2440587.5) * DAY_MS), int((window["end"] - 2440587.5) * DAY_MS))], MARGIN)
    for name, t in example:
        print(f"{name} | {shown(t)}")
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
