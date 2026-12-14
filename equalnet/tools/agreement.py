"""Advisory inter-coder agreement for tier assignments: Cohen's kappa, weighted kappa, disagreements and sample-size spread.

Design proposal. This computes agreement between two coders who rated the same items independently. It does not supply
coders: no coding was done here, so no kappa for the fourteen categories exists yet. Tiers are ordered, so weighted kappa is
reported next to the unweighted value, with the order given by the label list.
Direction. Kappa is 1 for perfect agreement, 0 for the agreement expected by chance from each coder's own tier frequencies, and
negative for less than chance. It is undefined, and reported as None, when both coders use the same single tier; when only one coder uses a single tier it is 0. Kappa depends on how
common each tier is, so it is reported with the raw agreement and the confusion matrix, never alone.
Sample size. With few items the spread of kappa is wide. kappa_spread simulates two coders who agree with a stated
probability and reports the mean and the central 95% range of kappa for a given number of items.

Usage:
  python agreement.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import sys

import numpy as np

SEED = 20261213


def confusion(a, b, labels=None):
    if len(a) != len(b) or len(a) < 2:
        raise ValueError("two coders and at least two items are needed")
    labels = list(labels) if labels is not None else sorted(set(a) | set(b))
    index = {label: i for i, label in enumerate(labels)}
    if any(x not in index for x in list(a) + list(b)):
        raise ValueError("a rating is not in the label list")
    m = np.zeros((len(labels), len(labels)))
    for x, y in zip(a, b):
        m[index[x], index[y]] += 1
    return labels, m


def kappa(a, b, labels=None, weights="none"):
    labels, m = confusion(a, b, labels)
    k = len(labels)
    p = m / m.sum()
    i, j = np.indices((k, k))
    if weights == "none":
        w = (i != j).astype(float)
    elif weights == "linear":
        w = np.abs(i - j) / (k - 1) if k > 1 else np.zeros((k, k))
    elif weights == "quadratic":
        w = ((i - j) / (k - 1)) ** 2 if k > 1 else np.zeros((k, k))
    else:
        raise ValueError("weights are none, linear or quadratic")
    expected = (w * np.outer(p.sum(axis=1), p.sum(axis=0))).sum()
    return None if expected == 0 else float(1.0 - (w * p).sum() / expected)


def raw_agreement(a, b) -> float:
    confusion(a, b)
    return sum(x == y for x, y in zip(a, b)) / len(a)


def disagreements(items, a, b, labels):
    labels, _ = confusion(a, b, labels)
    index = {label: i for i, label in enumerate(labels)}
    rows = [(abs(index[x] - index[y]), item, x, y) for item, x, y in zip(items, a, b) if x != y]
    return sorted(rows, key=lambda r: (-r[0], str(r[1])))


def bootstrap_ci(a, b, labels=None, weights="none", trials=2000, seed=SEED):
    rng = np.random.default_rng(seed)
    a, b = list(a), list(b)
    values = []
    for _ in range(trials):
        pick = rng.integers(0, len(a), len(a))
        try:
            v = kappa([a[i] for i in pick], [b[i] for i in pick], labels, weights)
        except ValueError:
            continue
        if v is not None:
            values.append(v)
    return (float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))) if len(values) > 50 else (None, None)


def kappa_spread(n, p_agree, k, trials=3000, seed=SEED):
    if not (n >= 2 and 0 <= p_agree <= 1 and k >= 2):
        raise ValueError("need n >= 2, a probability and at least two tiers")
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(trials):
        a = rng.integers(0, k, n)
        other = (a + rng.integers(1, k, n)) % k
        b = np.where(rng.random(n) < p_agree, a, other)
        v = kappa(list(a), list(b), list(range(k)))
        if v is not None:
            out.append(v)
    return float(np.mean(out)), float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def slow_weighted(a, b, labels, power):
    k = len(labels)
    idx = {l: i for i, l in enumerate(labels)}
    n = len(a)
    pa = [sum(idx[x] == i for x in a) / n for i in range(k)]
    pb = [sum(idx[y] == i for y in b) / n for i in range(k)]
    obs = sum((abs(idx[x] - idx[y]) / (k - 1)) ** power for x, y in zip(a, b)) / n
    exp = sum(pa[i] * pb[j] * (abs(i - j) / (k - 1)) ** power for i in range(k) for j in range(k))
    return 1 - obs / exp


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    print("simulated spread of kappa, two coders who agree 80% of the time on four tiers | items | mean | 2.5th | 97.5th percentile")
    spread = {}
    for n in (14, 28, 70, 140, 280):
        spread[n] = kappa_spread(n, 0.8, 4)
        print(f"{n} | {spread[n][0]:.3f} | {spread[n][1]:.3f} | {spread[n][2]:.3f}")
    a = ["y"] * 20 + ["y"] * 5 + ["n"] * 10 + ["n"] * 15
    b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
    expect("the textbook table of 50 items gives kappa 0.4 with 70% raw agreement", abs(kappa(a, b) - 0.4) < 1e-12 and abs(raw_agreement(a, b) - 0.7) < 1e-12)
    expect("perfect agreement gives 1 and complete reversal on two tiers gives -1", kappa([0, 1, 0, 1], [0, 1, 0, 1], [0, 1]) == 1.0 and kappa([0, 1, 0, 1], [1, 0, 1, 0], [0, 1]) == -1.0)
    rng = np.random.default_rng(SEED)
    x, y = list(rng.integers(0, 4, 60)), list(rng.integers(0, 4, 60))
    expect("linear and quadratic weighted kappa match a slow independent implementation", abs(kappa(x, y, [0, 1, 2, 3], "linear") - slow_weighted(x, y, [0, 1, 2, 3], 1)) < 1e-12 and abs(kappa(x, y, [0, 1, 2, 3], "quadratic") - slow_weighted(x, y, [0, 1, 2, 3], 2)) < 1e-12)
    expect("two coders who both use the same single tier leave kappa undefined, and one coder using a single tier gives 0", kappa([1, 1, 1, 1], [1, 1, 1, 1], [1, 2]) is None and kappa([1, 1, 1, 1], [1, 2, 1, 2], [1, 2]) == 0.0)
    big_a, big_b = list(rng.integers(0, 4, 4000)), list(rng.integers(0, 4, 4000))
    expect("independent random coders give kappa near 0", abs(kappa(big_a, big_b)) < 0.05)
    lo, hi = bootstrap_ci(a, b)
    expect("the bootstrap interval contains the estimate", lo < 0.4 < hi, f"{lo:.2f} to {hi:.2f}")
    expect("disagreements are listed from the furthest apart, with ties by item", disagreements(["i1", "i2", "i3"], [0, 1, 2], [2, 1, 1], [0, 1, 2])[0][:2] == (2, "i1"))
    expect("the simulated mean kappa matches its expected value 0.733 and the spread narrows with more items", abs(spread[280][0] - 0.7333) < 0.03 and all(spread[n][2] - spread[n][1] > spread[m][2] - spread[m][1] for n, m in ((14, 28), (28, 70), (70, 140), (140, 280))))
    expect("with 14 items the central 95% range of kappa is wider than 0.4", spread[14][2] - spread[14][1] > 0.4, f"width {spread[14][2] - spread[14][1]:.2f}")
    expect("bad inputs are refused", all(_raises(c) for c in (lambda: kappa([1], [1]), lambda: kappa([1, 2], [1]), lambda: kappa([1, 2], [1, 3], [1, 2]), lambda: kappa([1, 2], [1, 2], weights="cubic"), lambda: kappa_spread(1, 0.5, 3))))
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
