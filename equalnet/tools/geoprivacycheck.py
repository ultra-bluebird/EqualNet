"""Advisory re-identification test for planar-Laplace location noise and its composition.

Design proposal. The population here is synthetic: 143 home locations placed at random in a 10 km square. No real
trajectory data was reachable, so nothing below is a finding about any real person or dataset. A host may pass a
file of x, y positions in metres with --locations, which stays local. The adversary model is a known set of
candidate locations and equal priors. A user reports m noisy copies of one fixed location. The best guess is the
candidate with the smallest total distance to the reports, because the planar-Laplace density is proportional to
exp(-eps d). Moving traces, side information and timing are not modelled.

Noise. The planar-Laplace mechanism with parameter eps in 1 per metre adds a displacement with uniform angle and a
radius that is Gamma(2, 1/eps), so the mean radius is 2 / eps and the median is about 1.678 / eps.
Composition. For one fixed location, the log likelihood ratio between two candidates x and x' after m reports is
eps times the sum of (distance to x') minus (distance to x), and by the triangle inequality it is at most
m eps |x - x'|. That is additive composition: the total is eps times m. The simulation compares the same total
spread over many reports with the same eps repeated, as a success rate, which is not itself a privacy bound.

Usage:
  python geoprivacycheck.py [--locations FILE]
FILE holds one x,y pair per line in metres, at most 5,000 lines. Exit codes: 0 every check passed, 1 a check failed,
2 a usage or input error.
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np

SEED = 20261213
USERS = 143
SIDE = 10_000.0
EPS0 = 2.0 / 250.0
TRIALS = 2000
MAXLINES = 5000


def noise(eps: float, size, rng) -> np.ndarray:
    if not (isinstance(eps, (int, float)) and math.isfinite(eps) and eps > 0):
        raise ValueError("eps must be finite and positive, in 1 per metre")
    r = rng.gamma(2.0, 1.0 / eps, size)
    theta = rng.uniform(0.0, 2.0 * math.pi, size)
    return np.stack([r * np.cos(theta), r * np.sin(theta)], axis=-1)


def reid_rate(locations, eps: float, reports: int, trials: int, seed: int, chunk: int = 200) -> float:
    locations = np.asarray(locations, dtype=float)
    if locations.ndim != 2 or locations.shape[1] != 2 or len(locations) < 2 or not np.all(np.isfinite(locations)):
        raise ValueError("locations must be a finite array of at least 2 rows of x, y")
    if reports < 1 or trials < 1:
        raise ValueError("reports and trials must be at least 1")
    rng = np.random.default_rng(seed)
    correct = 0
    for start in range(0, trials, chunk):
        count = min(chunk, trials - start)
        users = rng.integers(0, len(locations), count)
        z = locations[users][:, None, :] + noise(eps, (count, reports), rng)
        diff = z[:, None, :, :] - locations[None, :, None, :]
        score = np.sqrt((diff ** 2).sum(-1)).sum(-1)
        correct += int((score.argmin(axis=1) == users).sum())
    return correct / trials


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory planar-Laplace re-identification test.")
    parser.add_argument("--locations")
    args = parser.parse_args(argv)
    rng = np.random.default_rng(SEED)
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    if args.locations:
        try:
            path = Path(args.locations)
            if path.stat().st_size > 1_000_000:
                raise ValueError("the file is too large")
            locations = np.loadtxt(path, delimiter=",", ndmin=2)
            if len(locations) > MAXLINES:
                raise ValueError("too many lines")
        except (OSError, ValueError) as err:
            print(f"cannot use the locations: {err}", file=sys.stderr)
            return 2
        label = "host locations"
    else:
        locations, label = rng.uniform(0.0, SIDE, (USERS, 2)), "synthetic"
    chance = 1.0 / len(locations)
    print(f"{label}: {len(locations)} candidates, chance {chance:.4f}, per-report eps {EPS0} per metre (mean radius {2 / EPS0:.0f} m), {TRIALS} trials a cell")
    print("reports | eps each | eps total | success")
    full, split = {}, {}
    for m in (1, 5, 10, 50):
        full[m] = reid_rate(locations, EPS0, m, TRIALS, SEED + m)
        print(f"{m} | {EPS0:.5f} | {EPS0 * m:.5f} | {full[m]:.3f}")
    for m in (5, 10, 50):
        split[m] = reid_rate(locations, EPS0 / m, m, TRIALS, SEED + 100 + m)
        print(f"{m} | {EPS0 / m:.5f} | {EPS0:.5f} | {split[m]:.3f}")
    se = math.sqrt(0.25 / TRIALS)
    sample = noise(EPS0, 200000, rng)
    radii = np.hypot(sample[:, 0], sample[:, 1])
    expect("the mean radius is 2 over eps and the median is 1.678 over eps", abs(radii.mean() * EPS0 / 2 - 1) < 0.02 and abs(np.median(radii) * EPS0 / 1.678 - 1) < 0.02, f"mean {radii.mean():.0f} m, median {np.median(radii):.0f} m")
    expect("the angle is uniform", abs(np.mean(sample[:, 0] / np.maximum(radii, 1e-12))) < 0.01)
    worst = 0.0
    for _ in range(10000):
        x, x2 = rng.uniform(0, SIDE, 2), rng.uniform(0, SIDE, 2)
        z = x + noise(EPS0, (5,), rng)
        ratio = EPS0 * (np.hypot(*(z - x2).T) - np.hypot(*(z - x).T)).sum()
        worst = max(worst, ratio - 5 * EPS0 * float(np.hypot(*(x - x2))))
    expect("the log likelihood ratio never exceeds m eps times the distance, so eps adds over reports", worst <= 1e-9, f"largest excess {worst:.2e}")
    expect("one report beats chance by a wide margin", full[1] > chance + 10 * se)
    expect("success does not fall as reports at the same eps increase", full[1] <= full[5] + 2 * se and full[5] <= full[10] + 2 * se and full[10] <= full[50] + 2 * se)
    expect("the same total eps split across m reports is no better for the attacker than repeating the eps", all(split[m] <= full[m] + 2 * se for m in (5, 10, 50)))
    expect("splitting the budget does not drive success below chance", all(split[m] > chance - 2 * se for m in (5, 10, 50)))
    expect("bad inputs are refused", all(_raises(c) for c in (lambda: noise(0.0, 3, rng), lambda: noise(float("nan"), 3, rng), lambda: reid_rate(np.zeros((1, 2)), 0.01, 1, 10, 1), lambda: reid_rate(locations, 0.01, 0, 10, 1))))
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
