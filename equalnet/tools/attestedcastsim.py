"""Advisory simulation of attested cast time: witness quorum, light-time floor, hash-chain anchoring, bundle check.

Design proposal. Nothing here talks to a network, a clock or a space link. It computes what a stated attestation
design implies and compares a closed form with a simulation. All rates are over assumed witness behaviour, not
measured behaviour of any real witness.
Model. A voter casts at true time T and claims T - delta, a backdating by delta. Each of w witnesses is independently
compromised with probability f. A compromised witness signs the claimed time. An honest witness signs the time it
saw, T plus a clock error that is normal with standard deviation sigma. A signature supports the claim when it lies
within tau of the claimed time. The claim is accepted when at least q signatures support it. The quorum is
q = w - floor((w - 1) / 3), the usual two-thirds rule. Backdating of at most about tau cannot be told apart from
clock error, so tau is the attested uncertainty. Latency enters as sigma: more jitter forces a larger tau.
Physical floor. A voter at distance D cannot know a beacon published at time b before b plus the one-way light time,
so a claimed cast time earlier than that is refused whatever the witnesses sign. The undetectable backdating left is
bounded by the beacon interval plus its latency jitter.
Hash chain. Each record is hashed with the previous head, so an altered record changes every later head. A chain
rebuilt from an altered record cannot match heads that a quorum of witnesses already holds. A hash chain proves a
record existed no later than the head that covers it, and only interaction with witnesses gives a lower bound.
Bundle Protocol. RFC 9171 defines the bundle creation time as the DTN time, in milliseconds since 2000-01-01, at
which the transmission request was received, and a bundle age block for nodes without an accurate clock. A creation
time is a claim. It is accepted as a cast time only when it agrees with the witnesses' attested time within tau, and a
creation time of zero is held. A block integrity block can sign the claim, which proves who made it and not when.
Whether DTN time counts leap seconds is not settled here.

Usage:
  python attestedcastsim.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import hashlib
import math
import sys
from math import comb, erf, sqrt

import numpy as np

C = 299_792_458
AU_KM = 149_597_870.7
SEED = 20261213


def owlt_ms(distance_km: float) -> float:
    if not (isinstance(distance_km, (int, float)) and math.isfinite(distance_km) and distance_km >= 0):
        raise ValueError("distance must be a finite number of kilometres, not negative")
    return distance_km * 1000.0 / C * 1000.0


def phi(x: float) -> float:
    return 0.5 * (1.0 + erf(x / sqrt(2.0)))


def check(w, q, f, delta, sigma, tau) -> None:
    if not (isinstance(w, int) and isinstance(q, int) and 1 <= q <= w and 0 <= f <= 1 and delta >= 0 and sigma > 0 and tau >= 0):
        raise ValueError("need integers 1 <= q <= w, 0 <= f <= 1, delta >= 0, sigma > 0 and tau >= 0")


def quorum(w: int) -> int:
    if not (isinstance(w, int) and w >= 1):
        raise ValueError("w must be a positive integer")
    return w - (w - 1) // 3


def p_within(delta: float, sigma: float, tau: float) -> float:
    return phi((tau - delta) / sigma) - phi((-tau - delta) / sigma)


def pmf(n: int, k: int, p: float) -> float:
    return comb(n, k) * p ** k * (1 - p) ** (n - k)


def accept_probability(w, q, f, delta, sigma, tau) -> float:
    check(w, q, f, delta, sigma, tau)
    ph = p_within(delta, sigma, tau)
    total = 0.0
    for c in range(w + 1):
        need = q - c
        tail = 1.0 if need <= 0 else sum(pmf(w - c, h, ph) for h in range(need, w - c + 1))
        total += pmf(w, c, f) * tail
    return min(1.0, total)


def honest_accept(w, q, sigma, tau) -> float:
    check(w, q, 0.0, 0.0, sigma, tau)
    p0 = p_within(0.0, sigma, tau)
    return min(1.0, sum(pmf(w, h, p0) for h in range(q, w + 1)))


def simulate(w, q, f, delta, sigma, tau, trials, seed) -> float:
    check(w, q, f, delta, sigma, tau)
    rng = np.random.default_rng(seed)
    compromised = rng.random((trials, w)) < f
    error = rng.normal(0.0, sigma, (trials, w))
    supports = compromised | (np.abs(error + delta) <= tau)
    return float(np.mean(supports.sum(axis=1) >= q))


def floor_ok(claimed_ms: float, beacon_ms: float, distance_km: float) -> bool:
    return claimed_ms >= beacon_ms + owlt_ms(distance_km)


def max_undetected_backdate(beacon_interval_ms: float, jitter_ms: float) -> float:
    if beacon_interval_ms < 0 or jitter_ms < 0:
        raise ValueError("interval and jitter must not be negative")
    return beacon_interval_ms + jitter_ms


def link(prev: bytes, record: bytes) -> bytes:
    return hashlib.sha256(prev + record).digest()


def build_chain(records, genesis: bytes = b"\x00" * 32) -> list:
    heads, head = [], genesis
    for record in records:
        head = link(head, record)
        heads.append(head)
    return heads


def matches_anchor(records, anchor_index: int, anchor_head: bytes, genesis: bytes = b"\x00" * 32) -> bool:
    if not 0 <= anchor_index < len(records):
        raise ValueError("anchor index out of range")
    return build_chain(records, genesis)[anchor_index] == anchor_head


def bundle_cast(creation_dtn_ms: int, attested_dtn_ms: int, tau_ms: float) -> tuple:
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (creation_dtn_ms, attested_dtn_ms)) or tau_ms < 0:
        raise ValueError("DTN times are non-negative integers of milliseconds and tau is not negative")
    if creation_dtn_ms == 0:
        return False, "held: the creation time is zero, so only the age block exists"
    if abs(creation_dtn_ms - attested_dtn_ms) <= tau_ms:
        return True, "accepted: the creation time agrees with the attested time"
    return False, "held: the creation time disagrees with the attested time"


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    print("false-accept rate of a backdating of 1000 ms, f 0.2, sigma 100 ms, tau 300 ms | w | q | rate")
    rates = []
    for w in (4, 7, 10, 13, 16, 22):
        rate = accept_probability(w, quorum(w), 0.2, 1000, 100, 300)
        rates.append(rate)
        print(f"w {w} | q {quorum(w)} | {rate:.3g}")
    print("latency as clock jitter, w 13, q 9, f 0.2, backdating 1000 ms, tau 3 sigma | sigma ms | false-accept | honest accept")
    jit = []
    for sigma in (50, 100, 200, 400, 800):
        fa = accept_probability(13, 9, 0.2, 1000, sigma, 3 * sigma)
        jit.append(fa)
        print(f"{sigma} | {fa:.3g} | {honest_accept(13, 9, sigma, 3 * sigma):.6f}")
    print("compromised fraction, w 13, q 9, backdating 1000 ms, sigma 100, tau 300 | f | false-accept")
    for f in (0.1, 0.2, 0.3, 0.4):
        print(f"{f} | {accept_probability(13, 9, f, 1000, 100, 300):.3g}")
    closed = accept_probability(13, 9, 0.4, 400, 200, 300)
    sim = simulate(13, 9, 0.4, 400, 200, 300, 200000, SEED)
    se = sqrt(closed * (1 - closed) / 200000)
    print(f"closed form {closed:.4f} against simulation {sim:.4f} over 200,000 trials (standard error {se:.4f})")
    expect("the closed form matches the simulation within 4 standard errors", abs(closed - sim) < 4 * se)
    expect("the quorum is 3 of 4, 5 of 7 and 9 of 13", (quorum(4), quorum(7), quorum(13)) == (3, 5, 9))
    expect("the false-accept rate falls as witnesses are added when f is 0.2", all(a > b for a, b in zip(rates, rates[1:])))
    expect("more clock jitter with tau at 3 sigma raises the false-accept rate", all(a < b for a, b in zip(jit, jit[1:])) and jit[-1] > 0.5)
    expect("backdating inside the tolerance is accepted, which is the attested uncertainty", accept_probability(13, 9, 0.0, 100, 50, 300) > 0.999)
    expect("backdating well beyond the tolerance with no collusion is refused", accept_probability(13, 9, 0.0, 1000, 100, 300) < 1e-6)
    expect("all witnesses compromised accepts anything, and none with a large backdating refuses", accept_probability(13, 9, 1.0, 5000, 100, 300) == 1.0 and accept_probability(13, 9, 0.0, 5000, 100, 300) < 1e-9)
    expect("honest packets are accepted at tau of 3 sigma", honest_accept(13, 9, 100, 300) > 0.999999)
    one_au = owlt_ms(AU_KM)
    expect("the light time at 1 AU is 499.0 seconds", abs(one_au / 1000 - 499.0) < 0.01, f"{one_au / 1000:.3f} s")
    expect("a claim earlier than beacon plus light time is refused, and at it is accepted", not floor_ok(1_000_000 + one_au - 1, 1_000_000, AU_KM) and floor_ok(1_000_000 + one_au, 1_000_000, AU_KM))
    expect("the undetectable backdating is the beacon interval plus its jitter", max_undetected_backdate(1000, 250) == 1250)
    records = [b"cast one", b"cast two", b"cast three", b"cast four"]
    heads = build_chain(records)
    expect("an intact chain matches its anchored head", matches_anchor(records, 3, heads[3]))
    altered = records[:1] + [b"cast two, backdated"] + records[2:]
    expect("an altered record changes every later head", all(a != b for a, b in zip(build_chain(altered)[1:], heads[1:])) and build_chain(altered)[0] == heads[0])
    expect("a chain rebuilt from an altered record does not match the anchored head", not matches_anchor(altered, 3, heads[3]))
    expect("a creation time near the attested time is accepted, zero is held, a far one is held", bundle_cast(1000, 1100, 300)[0] and not bundle_cast(0, 1100, 300)[0] and not bundle_cast(5000, 1100, 300)[0])
    bad = (lambda: accept_probability(0, 1, 0.1, 1, 1, 1), lambda: accept_probability(5, 6, 0.1, 1, 1, 1), lambda: accept_probability(5, 3, 1.5, 1, 1, 1), lambda: accept_probability(5, 3, 0.1, 1, 0, 1), lambda: owlt_ms(-1), lambda: bundle_cast(-1, 0, 1), lambda: quorum(0), lambda: matches_anchor(records, 9, heads[0]))
    expect("bad inputs are refused", all(_raises(c) for c in bad))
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
