"""Advisory entropy and failure accounting for a BCH(127) code-offset fuzzy extractor.

Design proposal. It computes what the stated code structure implies and measures nothing about any person. The
bit-error rate p and its correlation rho must come from the host's own repeated readings, which stay host-local:
estimate_ber takes an array of flips against the host's enrollment reference and returns only the two numbers.
No neural bit-error rate is assumed or supplied here. Every number below that uses p or rho is a table over
assumed values, not a measurement.

Code. A narrow-sense BCH code of length 127 and designed correction t has dimension k = 127 minus the size of the
union of the cyclotomic cosets of 1 to 2t modulo 127, computed here and not typed in. k is at most 127, so no
code has k of 128 or more. Helper data in a code-offset construction leaks n - k bits, so for a uniform 127-bit
response the residual min-entropy is at most k.
Failure. A block of n bits with t correctable errors fails when more than t bits flip. With independent flips the
count is binomial(n, p). With correlated flips it is modelled as beta-binomial with mean p and intra-block
correlation rho, where rho = 1 / (alpha + beta + 1). The correlation estimate is by moments: the block count
variance is n p q (1 + (n - 1) rho).
Entropy accounting, with directions. Higher residual min-entropy means more secret bits remain given the helper
data. Fewer exposed bits (n - k) means less leakage. By the leftover hash lemma a key of L bits that is within
2^-s of uniform can be extracted only if L is at most the residual minus 2 s, so a key derivation function cannot
add entropy. A cap on credited or exposed bits is a different quantity from the residual and is tabulated against it.

Usage:
  python pufentropycheck.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import math
import sys

import numpy as np

N = 127
KEYBITS = 128
SEED = 20261213


def coset_ids(n: int) -> dict:
    ids = {}
    for start in range(1, n):
        if start in ids:
            continue
        members, x = [], start
        while x not in members:
            members.append(x)
            x = 2 * x % n
        for member in members:
            ids[member] = (start, len(members))
    return ids


def bch_table(n: int = N) -> list:
    ids = coset_ids(n)
    chosen = {}
    by_k = {}
    for t in range(1, (n - 1) // 2 + 1):
        for i in (2 * t - 1, 2 * t):
            chosen[ids[i][0]] = ids[i][1]
        k = n - sum(chosen.values())
        if k < 1:
            break
        by_k[k] = t
    return sorted(((t, k) for k, t in by_k.items()))


def pfail(n: int, t: int, p: float, rho: float = 0.0) -> float:
    if not (isinstance(n, int) and n >= 1 and isinstance(t, int) and 0 <= t < n and 0 < p < 1 and 0 <= rho < 1):
        raise ValueError("need integer n >= 1, 0 <= t < n, p in (0, 1) and rho in [0, 1)")
    if rho == 0:
        return sum(float(math.comb(n, i)) * p ** i * (1 - p) ** (n - i) for i in range(t + 1, n + 1))
    s = 1 / rho - 1
    a, b = p * s, (1 - p) * s
    base = math.lgamma(n + 1) - math.lgamma(a + b + n) + math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    return sum(math.exp(base - math.lgamma(i + 1) - math.lgamma(n - i + 1) + math.lgamma(i + a) + math.lgamma(n - i + b)) for i in range(t + 1, n + 1))


def keyfail(block: float, k: int, keybits: int = KEYBITS) -> float:
    return 1 - (1 - block) ** math.ceil(keybits / k)


def residual_min_entropy(h: float, n: int, k: int) -> float:
    if not (0 <= h <= n and 1 <= k <= n):
        raise ValueError("need 0 <= h <= n and 1 <= k <= n")
    return max(0.0, h - (n - k))


def extractable_bits(residual: float, security_bits: float) -> float:
    if residual < 0 or security_bits < 0:
        raise ValueError("residual and security bits must not be negative")
    return max(0.0, residual - 2 * security_bits)


def estimate_ber(flips, n: int = N) -> dict:
    a = np.asarray(flips)
    if a.ndim != 2 or a.shape[1] % n or a.shape[0] < 1 or not np.isin(a, (0, 1)).all():
        raise ValueError("flips must be a 2D array of 0 and 1 with a column count that is a multiple of the block length")
    counts = a.reshape(a.shape[0], -1, n).sum(axis=2).ravel().astype(float)
    blocks = counts.size
    if blocks < 30:
        raise ValueError("need at least 30 blocks")
    p = counts.mean() / n
    if not 0 < p < 1:
        raise ValueError("no errors or all errors, so the correlation cannot be estimated")
    var = counts.var(ddof=1)
    return {"p": p, "rho": max(0.0, (var / (n * p * (1 - p)) - 1) / (n - 1)), "blocks": blocks, "se_p": math.sqrt(var / blocks) / n, "block_fail_rate_at": counts}


def simulate_flips(p: float, rho: float, readings: int, blocks: int, rng) -> np.ndarray:
    if rho == 0:
        return (rng.random((readings, blocks * N)) < p).astype(np.int8)
    s = 1 / rho - 1
    pj = rng.beta(p * s, (1 - p) * s, size=(readings, blocks, 1))
    return (rng.random((readings, blocks, N)) < pj).astype(np.int8).reshape(readings, blocks * N)


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    table = bch_table()
    kof = dict(table)
    print("t | k | exposed n-k | residual bits if uniform | blocks for 128 bits | exposed within 16 bits")
    for t, k in table:
        print(f"{t} | {k} | {N - k} | {k} | {math.ceil(KEYBITS / k)} | {'yes' if N - k <= 16 else 'no'}")
    ps = (0.01, 0.02, 0.05, 0.10)
    for rho in (0.0, 0.05):
        print(f"block failure, rho {rho} | " + " | ".join(f"p {p}" for p in ps))
        for t, k in table:
            if t in (1, 2, 5, 10, 15, 21, 31):
                print(f"t {t} | " + " | ".join(f"{pfail(N, t, p, rho):.3g}" for p in ps))
    print("smallest t with whole-key failure at most 1e-6 (128 bit key, several blocks) | " + " | ".join(f"p {p}" for p in ps))
    for rho in (0.0, 0.05):
        cells = []
        for p in ps:
            found = next((t for t, k in table if keyfail(pfail(N, t, p, rho), k) <= 1e-6), None)
            cells.append(f"t {found}, k {kof[found]}" if found else "none")
        print(f"rho {rho} | " + " | ".join(cells))
    print("residual bits | security bits s | key bits extractable")
    for s in (16, 20, 32):
        print(f"64 | {s} | {extractable_bits(64, s):.0f}")
    print("response min-entropy h of 127 | residual at t 10 | residual at t 1")
    for h in (127, 110, 95, 80):
        print(f"{h} | {residual_min_entropy(h, N, kof[10]):.0f} | {residual_min_entropy(h, N, kof[1]):.0f}")
    expect("no code has k of 128 or more, and k is at most 127", max(kof.values()) <= 127)
    expect("t 1 gives k 120 and t 10 gives k 64, matching the supplied figures", kof[1] == 120 and kof[10] == 64)
    expect("k falls as t rises", all(a[1] > b[1] for a, b in zip(table, table[1:])))
    expect("helper data leaks n - k bits, 7 at t 1 and 63 at t 10", N - kof[1] == 7 and N - kof[10] == 63)
    expect("only t 1 and t 2 keep the exposed bits within 16", [t for t, k in table if N - k <= 16] == [1, 2])
    expect("failure falls as t rises and rises with p", all(pfail(N, 10, p) < pfail(N, 5, p) for p in ps) and pfail(N, 10, 0.02) < pfail(N, 10, 0.05))
    expect("correlation raises the failure past the mean error count", pfail(N, 10, 0.05, 0.05) > 2 * pfail(N, 10, 0.05))
    expect("the beta-binomial tends to the binomial as rho falls", abs(pfail(N, 10, 0.05, 1e-9) - pfail(N, 10, 0.05)) < 1e-6)
    expect("with a uniform response the residual is k, and a weaker response leaves less", residual_min_entropy(127, N, 64) == 64 and residual_min_entropy(95, N, 64) == 32 and residual_min_entropy(60, N, 64) == 0)
    expect("a derivation function cannot add entropy: 64 residual bits at 32 bit security extract 0", extractable_bits(64, 32) == 0 and extractable_bits(64, 16) == 32)
    rng = np.random.default_rng(SEED)
    correlated = estimate_ber(simulate_flips(0.05, 0.05, 400, 20, rng))
    expect("the estimator recovers p and rho from correlated simulated flips", abs(correlated["p"] - 0.05) < 0.003 and abs(correlated["rho"] - 0.05) < 0.01, f"p {correlated['p']:.4f}, rho {correlated['rho']:.4f}, {correlated['blocks']} blocks")
    independent = estimate_ber(simulate_flips(0.05, 0.0, 400, 20, rng))
    expect("the estimator finds no correlation in independent flips", independent["rho"] < 0.005, f"rho {independent['rho']:.4f}")
    counts = correlated["block_fail_rate_at"]
    observed = float(np.mean(counts > 10))
    predicted = pfail(N, 10, correlated["p"], correlated["rho"])
    expect("the failure predicted from the estimates matches the simulated failure at t 10", abs(predicted - observed) < 0.2 * observed, f"predicted {predicted:.4f}, observed {observed:.4f}, independent model {pfail(N, 10, correlated['p']):.4f}")
    expect("bad inputs are refused", all(_raises(c) for c in (lambda: pfail(127, 10, 0.0), lambda: pfail(127, 200, 0.05), lambda: pfail(127, 10, 0.05, 1.0), lambda: estimate_ber([[0, 1]]), lambda: estimate_ber(np.zeros((40, 127))), lambda: residual_min_entropy(200, 127, 64), lambda: extractable_bits(-1, 5))))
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
