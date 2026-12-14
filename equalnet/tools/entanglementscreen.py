"""Advisory screening simulation: can a passive drag alert on a tag tell an entangled animal from a free one?

Design proposal. This tests a detector on synthetic data and nothing else. The tag signal is a dimensionless drag proxy, the ratio of
measured drag to the animal's own long-run mean, so it carries no units. It has a daily cycle, autocorrelated noise and, for an
entangled animal, a persistent rise of delta from the onset. Every value of the noise, the cycle and the rise is assumed, so the results
describe how the method behaves and say nothing about any real species. Real tag data would replace the generator.
Detector. Each animal's own first days give a mean for each time of day, a spread and a lag-one autocorrelation. After that, a one-sided cumulative sum of
the standardised residual, whitened with that autocorrelation, with an allowance k of 0.25 spreads raises an alert when it passes a threshold h, and then restarts.
Without the whitening, autocorrelated noise made almost every free animal alert within 30 days at every threshold up to 40. The detector sets off an alert to a
person. It does not touch, tag, move or augment any animal.
Metrics. Detection rate is the share of entangled animals with an alert in the 24 hours from onset. The false-alert rate per day is the share
of free animal-days with any alert, which matches the 24-hour window and gives the ROC. The false-alert chance over 30 days is the share
of free animals with any alert in 30 days, which is what a responder lives with. Higher detection and lower false alerts are better.
Pass criteria are a decision for the people responsible for the animals and for a welfare review, and are not set here.

Usage:
  python entanglementscreen.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import math
import sys

import numpy as np

SLOTS = 144
WINDOW = 144
SEED = 20261214
THRESHOLDS = (0.5, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 30, 40, 60, 80)


def simulate(n, delta, days, base_days, seed, phi=0.7, sigma=0.15, diel=0.2):
    if not (n >= 10 and days > base_days >= 3 and 0 <= delta <= 2 and 0 <= phi < 1 and sigma > 0 and 0 <= diel < 1):
        raise ValueError("bad simulation parameters")
    rng = np.random.default_rng(seed)
    T, b = days * SLOTS, base_days * SLOTS
    e = np.empty((n, T))
    e[:, 0] = rng.normal(0, sigma, n)
    step = sigma * math.sqrt(1 - phi ** 2)
    for t in range(1, T):
        e[:, t] = phi * e[:, t - 1] + rng.normal(0, step, n)
    t = np.arange(T)
    base = 1 + diel * np.sin(2 * np.pi * t / SLOTS)
    onset = rng.integers(b + SLOTS, T - WINDOW, n)
    mult = np.where(t[None, :] >= onset[:, None], 1 + delta, 1.0)
    return base[None, :] * mult + e, onset


def standardise(X, base_days):
    n, T = X.shape
    b = base_days * SLOTS
    mu = X[:, :b].reshape(n, base_days, SLOTS).mean(axis=1)
    resid = X[:, :b] - np.tile(mu, (1, base_days))
    sd = np.sqrt((resid ** 2).sum(axis=1) / (b - SLOTS))
    full = (X - mu[:, np.arange(T) % SLOTS]) / sd[:, None]
    r = resid / sd[:, None]
    phi = np.clip((r[:, 1:] * r[:, :-1]).sum(axis=1) / (r[:, :-1] ** 2).sum(axis=1), 0.0, 0.95)
    w = full.copy()
    w[:, 1:] = (full[:, 1:] - phi[:, None] * full[:, :-1]) / np.sqrt(1 - phi ** 2)[:, None]
    return w[:, b:]


def alerts(z, h, k=0.25):
    if h <= 0 or k < 0:
        raise ValueError("the threshold must be positive and the allowance not negative")
    s = np.zeros(z.shape[0])
    a = np.zeros(z.shape, dtype=bool)
    for t in range(z.shape[1]):
        s = np.maximum(0.0, s + z[:, t] - k)
        hit = s > h
        a[:, t] = hit
        s[hit] = 0.0
    return a


def rates(free_alerts, ent_alerts, onset_rel):
    n, T = free_alerts.shape
    per_day = free_alerts.reshape(n, T // SLOTS, SLOTS).any(axis=2).mean()
    over_30 = free_alerts.any(axis=1).mean()
    idx = onset_rel[:, None] + np.arange(WINDOW)[None, :]
    detect = ent_alerts[np.arange(ent_alerts.shape[0])[:, None], idx].any(axis=1).mean()
    return float(per_day), float(over_30), float(detect)


def auc(points):
    pts = sorted(set(points) | {(0.0, 0.0), (1.0, 1.0)})
    return float(sum((x2 - x1) * (y1 + y2) / 2 for (x1, y1), (x2, y2) in zip(pts, pts[1:])))


def roc(deltas, n=200, days=37, base_days=7, seed=SEED):
    free = standardise(simulate(n, 0.0, days, base_days, seed)[0], base_days)
    cohorts = {}
    for i, d in enumerate(deltas):
        X, onset = simulate(n, d, days, base_days, seed + 1 + i)
        cohorts[d] = (standardise(X, base_days), onset - base_days * SLOTS)
    table = {d: [] for d in deltas}
    for h in THRESHOLDS:
        fa = alerts(free, h)
        for d, (z, o) in cohorts.items():
            table[d].append((h,) + rates(fa, alerts(z, h), o))
    return table


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    deltas = (0.0, 0.1, 0.2, 0.4)
    table = roc(deltas)
    areas = {d: auc([(r[1], r[3]) for r in rows]) for d, rows in table.items()}
    print("rise delta | AUC | threshold h | false alerts per animal-day | false-alert chance over 30 days | detection within 24 h")
    for d, rows in table.items():
        for r in rows:
            if r[0] in (2, 5, 10, 20):
                print(f"{d} | {areas[d]:.3f} | {r[0]} | {r[1]:.4f} | {r[2]:.3f} | {r[3]:.3f}")
    print("operating points | delta | best detection with a 30-day false-alert chance of 5% or less | smallest 30-day false-alert chance with detection of 90% or more")
    for d, rows in table.items():
        ok = [r for r in rows if r[2] <= 0.05]
        good = [r for r in rows if r[3] >= 0.90]
        print(f"{d} | {max((r[3] for r in ok), default=float('nan')):.3f} (h {max(ok, key=lambda r: r[3])[0] if ok else 'none'}) | " + (f"{min(r[2] for r in good):.3f}" if good else "none reaches 90%"))
    expect("with no rise the detector is no better than chance (AUC near 0.5)", abs(areas[0.0] - 0.5) < 0.07, f"{areas[0.0]:.3f}")
    expect("the AUC rises with the size of the rise, except that a rise of 10% may be too small to separate from the null", areas[0.0] + 0.03 < areas[0.2] < areas[0.4] <= 1.0 and areas[0.1] > areas[0.0] - 0.03, ", ".join(f"{d}: {a:.3f}" for d, a in areas.items()))
    expect("the 30-day false-alert chance never rises as the threshold rises", all(b[2] <= a[2] + 1e-12 for rows in table.values() for a, b in zip(rows, rows[1:])))
    expect("detection and false alerts per day do not rise by more than 0.03 as the threshold rises", all(b[1] <= a[1] + 0.03 and b[3] <= a[3] + 0.03 for rows in table.values() for a, b in zip(rows, rows[1:])))
    expect("every rate is between 0 and 1", all(0 <= v <= 1 for rows in table.values() for r in rows for v in r[1:]))
    again = roc((0.2,), n=60, seed=7)
    expect("the same seed gives the same table", again == roc((0.2,), n=60, seed=7))
    z = standardise(simulate(50, 0.0, 17, 7, 3)[0], 7)
    expect("the standardised residual of a free animal is centred near 0 with a spread near 1", abs(float(z.mean())) < 0.1 and 0.8 < float(z.std()) < 1.4, f"mean {z.mean():.3f}, spread {z.std():.3f}")
    expect("an alert needs a positive threshold, and bad parameters are refused", all(_raises(c) for c in (lambda: alerts(z, 0), lambda: simulate(5, 0.1, 37, 7, 1), lambda: simulate(50, -0.1, 37, 7, 1), lambda: simulate(50, 0.1, 5, 7, 1), lambda: simulate(50, 0.1, 37, 7, 1, phi=1.0))))
    print("problems", results.count(False))
    return 1 if False in results else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
