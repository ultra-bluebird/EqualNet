"""Advisory simulation of non-reveal liveness without deposits, using time-locked openings.

Design proposal. This tests a hypothesis, not a product. The cryptographic primitives (RSA modulus generation, AES-GCM
and SHA-256) come from the external `cryptography` library. The time-lock puzzle is a minimal Rivest-Shamir-Wagner
repeated-squaring model with toy sizes, used only to measure cost and to exercise opening, malformed and mismatched
puzzles. It is not a production implementation: a deployment should use an audited time-lock library, and whether any
such library has been audited was not verified here.
Protocols compared, with no deposit and no wealth test in any of them.
plain: reveals that do not arrive are ignored when the window closes.
timelock: every commitment carries a time-locked opening that anyone can force open after a delay, so a withheld vote is
counted. A strategic voter may submit a malformed puzzle; a malformed puzzle is caught at commit time with probability d.
Strategic voters. A coalition of k voters who prefer a pass reveal last, after seeing everyone else. They withhold when
revealing would make the vote fail and withholding would instead leave the vote without a decision, which they prefer to
a recorded loss. A decision needs at least a share theta of the electorate to be counted. Honest voters fail to reveal at
random with probability a, for example from an outage.
Direction. A lower no-decision rate is better for liveness. A lower attack-success rate is better. The attack is counted
only when withholding turned a recorded failure into no decision.
Timing. A puzzle that needs D hours of sequential work opens D hours after a solver starts, and a solver starts when it sees
the commitment. To avoid opening any vote before the commit window closes plus the allowance, D must be at least the
adversary speed-up times the whole commit window plus the allowance. A commitment made c hours before close then opens at
D - c hours after close, which must not be later than tally-final, so only commitments made at least D minus tally-final hours
before close are protected.

Usage:
  python timelockliveness.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import hashlib
import math
import os
import secrets
import sys
import time
from dataclasses import dataclass

import numpy as np
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SEED = 20261213
COMMIT_WINDOW_H, ALLOWANCE_H, TALLY_AFTER_CLOSE_H = 72.0, 0.5, 25.0


def commitment(voter: str, choice: str, salt: str) -> str:
    return hashlib.sha256(f"{voter}|{choice}|{salt}".encode()).hexdigest()


def modulus(bits: int = 1024) -> tuple:
    if bits < 512:
        raise ValueError("the modulus must be at least 512 bits")
    nums = rsa.generate_private_key(public_exponent=65537, key_size=bits).private_numbers()
    return nums.p * nums.q, (nums.p - 1) * (nums.q - 1)


@dataclass(frozen=True)
class Puzzle:
    n: int
    a: int
    t: int
    nonce: bytes
    ct: bytes
    commit: str


def keyof(b: int, n: int) -> bytes:
    return hashlib.sha256(b.to_bytes((n.bit_length() + 7) // 8, "big")).digest()


def make_puzzle(voter: str, choice: str, salt: str, t: int, mod: tuple, commit_for=None) -> Puzzle:
    if not isinstance(t, int) or t < 1:
        raise ValueError("t must be a positive integer number of squarings")
    n, phi = mod
    a = secrets.randbelow(n - 3) + 2
    b = pow(a, pow(2, t, phi), n)
    commit = commit_for or commitment(voter, choice, salt)
    nonce = os.urandom(12)
    ct = AESGCM(keyof(b, n)).encrypt(nonce, f"{choice}|{salt}".encode(), commit.encode())
    return Puzzle(n, a, t, nonce, ct, commit)


def force_open(puzzle: Puzzle, voter: str) -> tuple:
    x = puzzle.a
    for _ in range(puzzle.t):
        x = x * x % puzzle.n
    try:
        plain = AESGCM(keyof(x, puzzle.n)).decrypt(puzzle.nonce, puzzle.ct, puzzle.commit.encode()).decode()
    except InvalidTag:
        return "malformed", None
    choice, _, salt = plain.partition("|")
    if choice not in ("yes", "no") or commitment(voter, choice, salt) != puzzle.commit:
        return "mismatch", None
    return "opened", choice


def squaring_seconds(bits: int = 2048, count: int = 20000) -> float:
    n = (1 << (bits - 1)) | secrets.randbits(bits - 1) | 1
    x = secrets.randbits(bits - 8)
    start = time.perf_counter()
    for _ in range(count):
        x = x * x % n
    return (time.perf_counter() - start) / count


def squarings_for(delay_s: float, per_squaring_s: float) -> int:
    if delay_s <= 0 or per_squaring_s <= 0:
        raise ValueError("delay and squaring time must be positive")
    return math.ceil(delay_s / per_squaring_s)


def min_delay_hours(speedup: float) -> float:
    if speedup < 1:
        raise ValueError("the adversary speed-up is at least 1")
    return speedup * (COMMIT_WINDOW_H + ALLOWANCE_H)


def min_protected_lead_hours(delay_h: float) -> float:
    return max(0.0, delay_h - TALLY_AFTER_CLOSE_H)


def play(protocol: str, n: int, q: float, k: int, a: float, theta: float, d: float, cores: int, runs: int, seed: int) -> dict:
    if protocol not in ("plain", "timelock") or not (0 <= k < n and 0 <= q <= 1 and 0 <= a <= 1 and 0 < theta <= 1 and 0 <= d <= 1 and cores >= 0 and runs >= 1):
        raise ValueError("bad simulation parameters")
    rng = np.random.default_rng(seed)
    absent = rng.binomial(n - k, a, runs)
    honest = n - k - absent
    yes_o = rng.binomial(honest, q)
    no_o = honest - yes_o
    need = math.ceil(theta * n)
    yes_f, no_f = yes_o + k, no_o
    full = np.where(honest + k < need, 0, np.where(yes_f > no_f, 1, -1))
    withhold = (full == -1) & (honest < need) & (k > 0)
    if protocol == "plain":
        turnout = np.where(withhold, honest, honest + k)
        yes = np.where(withhold, yes_o, yes_f)
        no = no_o
    else:
        opened_strat = np.where(withhold, np.minimum(rng.binomial(k, d, runs), cores), k)
        opened_abs = np.minimum(absent, np.maximum(0, cores - np.where(withhold, opened_strat, 0)))
        yes_abs = rng.binomial(opened_abs, q)
        turnout = honest + opened_strat + opened_abs
        yes = yes_o + opened_strat + yes_abs
        no = no_o + opened_abs - yes_abs
    final = np.where(turnout < need, 0, np.where(yes > no, 1, -1))
    return {"no_decision": float(np.mean(final == 0)), "attack": float(np.mean(withhold & (final == 0)))}


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    s = squaring_seconds()
    print(f"measured cost of one 2048-bit modular squaring in plain Python integers: {s * 1e6:.1f} microseconds")
    print("decryption cost | delay on one core | squarings | core-hours for one forced opening")
    for hours in (24.5, 72.5, 96.0):
        print(f"{hours} h | {hours} h | {squarings_for(hours * 3600, s):.3e} | {hours}")
    print("a faster adversary shortens the real delay: safe delay D for speed-up alpha =", ", ".join(f"{al}x: {min_delay_hours(al):.1f} h" for al in (1, 2, 10)))
    print("protected commitments: a commitment made at least this many hours before close can be forced open by tally-final | delay | lead")
    for dh in (min_delay_hours(1), min_delay_hours(2), min_delay_hours(10)):
        print(f"{dh:.1f} h | {min_protected_lead_hours(dh):.1f} h before close, out of a {COMMIT_WINDOW_H:.0f} h commit window")
    n, q, theta, a = 101, 0.40, 0.90, 0.05
    print(f"simulation n {n}, others vote yes with probability {q}, quorum {theta}, honest absence {a}, 40,000 runs a cell")
    print("protocol | k strategic | detection d | cores | no decision | attack success")
    plain = {k: play("plain", n, q, k, a, theta, 1.0, 0, 40000, SEED + k) for k in (0, 5, 10, 15)}
    for k, r in plain.items():
        print(f"plain | {k} | - | - | {r['no_decision']:.4f} | {r['attack']:.4f}")
    lock = {}
    for k in (0, 5, 10, 15):
        for d in (1.0, 0.9, 0.5):
            lock[(k, d, 16)] = play("timelock", n, q, k, a, theta, d, 16, 40000, SEED + k)
            r = lock[(k, d, 16)]
            print(f"timelock | {k} | {d} | 16 | {r['no_decision']:.4f} | {r['attack']:.4f}")
    for cores in (2, 4, 64):
        lock[(10, 1.0, cores)] = play("timelock", n, q, 10, a, theta, 1.0, cores, 40000, SEED + 10)
        r = lock[(10, 1.0, cores)]
        print(f"timelock | 10 | 1.0 | {cores} | {r['no_decision']:.4f} | {r['attack']:.4f}")
    mod = modulus(1024)
    voter, salt = "v1", "salt1"
    p = make_puzzle(voter, "yes", salt, 3000, mod)
    expect("a forced opening recovers the vote and matches the commitment", force_open(p, voter) == ("opened", "yes"))
    broken = Puzzle(p.n, p.a, p.t, p.nonce, bytes([p.ct[0] ^ 1]) + p.ct[1:], p.commit)
    expect("a malformed puzzle cannot be opened and is recorded as malformed", force_open(broken, voter) == ("malformed", None))
    other = make_puzzle(voter, "no", salt, 3000, mod, commit_for=commitment(voter, "yes", salt))
    expect("a puzzle that opens to a vote other than the commitment is recorded as a mismatch", force_open(other, voter) == ("mismatch", None))
    expect("a puzzle opened under the wrong voter name is a mismatch", force_open(p, "v2") == ("mismatch", None))
    small, large = make_puzzle(voter, "no", salt, 20000, mod), make_puzzle(voter, "no", salt, 40000, mod)
    t0 = time.perf_counter(); force_open(small, voter); t1 = time.perf_counter(); force_open(large, voter); t2 = time.perf_counter()
    expect("the opening cost grows in proportion to the number of squarings", 1.5 < (t2 - t1) / (t1 - t0) < 2.7, f"ratio {(t2 - t1) / (t1 - t0):.2f}")
    expect("the measured squaring time lets the cost of a 72.5 hour delay be stated", 1e-6 < s < 1e-3 and squarings_for(72.5 * 3600, s) > 1e9)
    expect("for an adversary no faster than the reference the safe delay is 72.5 hours and commitments made 47.5 hours before close or earlier are protected", min_delay_hours(1) == 72.5 and min_protected_lead_hours(min_delay_hours(1)) == 47.5)
    expect("plain commit-reveal lets the coalition deny a decision once it is pivotal for the quorum", plain[10]["attack"] > 0.3 and plain[0]["attack"] == 0.0)
    expect("time-locked openings remove the attack when every puzzle is verified (d of 1)", all(lock[(k, 1.0, 16)]["attack"] == 0.0 for k in (0, 5, 10, 15)))
    expect("an unverified puzzle brings the attack back once the miss rate is large enough: at k of 15 and d of 0.5", lock[(15, 0.5, 16)]["attack"] > 0.01 and lock[(15, 1.0, 16)]["attack"] == 0.0)
    expect("time-locked openings also recover honest absentees, lowering the no-decision rate at k of 0", lock[(0, 1.0, 16)]["no_decision"] < plain[0]["no_decision"])
    expect("too few opening cores bring back the stall for a large coalition", lock[(10, 1.0, 2)]["no_decision"] > lock[(10, 1.0, 64)]["no_decision"])
    bad = (lambda: modulus(128), lambda: make_puzzle("v", "yes", "s", 0, mod), lambda: squarings_for(0, 1e-6), lambda: min_delay_hours(0.5), lambda: play("deposit", 10, 0.5, 1, 0.1, 0.5, 1.0, 4, 10, 1), lambda: play("plain", 10, 0.5, 10, 0.1, 0.5, 1.0, 4, 10, 1))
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
