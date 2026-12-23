#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Authentication without round trips: a pinned genesis commitment, hash-based one-time signatures under a
# Merkle root, and threshold handovers that a verifier can check offline, centuries later.
# Labels: [established] standard construction, [assumption], [design] proposal.
# ILLUSTRATIVE ONLY. This is a teaching-grade Winternitz one-time signature (w = 16) with address-bound hashing,
# not a reviewed implementation. A real deployment should use a standardized hash-based scheme from a vetted
# library. Only SHA-256 is used. Random seeds are supplied by the caller. No keys are generated here.

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

N = 32
W = 16
LEN1 = 64
LEN2 = 3
LEN = LEN1 + LEN2          # 67 chains
P_CHAIN, P_LEAF, P_NODE, P_SK, P_PK = 1, 2, 3, 4, 5


def _h(prefix: int, *parts: bytes) -> bytes:
    return hashlib.sha256(bytes([prefix]) + b"".join(parts)).digest()


def _addr(leaf: int, chain: int, step: int) -> bytes:
    return leaf.to_bytes(4, "big") + chain.to_bytes(2, "big") + step.to_bytes(2, "big")


def _advance(x: bytes, leaf: int, chain: int, start: int, steps: int) -> bytes:
    for s in range(start, start + steps):
        x = _h(P_CHAIN, _addr(leaf, chain, s), x)
    return x


def _digits(message: bytes) -> list:
    d = hashlib.sha256(message).digest()
    nibbles = []
    for byte in d:
        nibbles += [byte >> 4, byte & 15]
    checksum = sum(W - 1 - v for v in nibbles)
    nibbles += [(checksum >> 8) & 15, (checksum >> 4) & 15, checksum & 15]
    return nibbles


def _secret(seed: bytes, leaf: int, chain: int) -> bytes:
    return _h(P_SK, seed, leaf.to_bytes(4, "big"), chain.to_bytes(2, "big"))


def _public_hash(seed: bytes, leaf: int) -> bytes:
    tops = [_advance(_secret(seed, leaf, c), leaf, c, 0, W - 1) for c in range(LEN)]
    return _h(P_PK, *tops)


def _merkle_levels(leaves: list) -> list:
    levels = [leaves]
    while len(levels[-1]) > 1:
        cur = levels[-1]
        levels.append([_h(P_NODE, cur[i], cur[i + 1]) for i in range(0, len(cur), 2)])
    return levels


@dataclass(frozen=True)
class Signature:
    leaf_index: int
    chains: tuple
    path: tuple

    def size_bytes(self) -> int:
        return 4 + N * len(self.chains) + N * len(self.path)


class MerkleSigner:
    """Stateful. Each one-time key signs once. The counter must be stored durably by the caller."""

    def __init__(self, seed: bytes, height: int, next_leaf: int = 0) -> None:
        if len(seed) < 32:
            raise ValueError("seed must be at least 32 bytes")
        if not 1 <= height <= 16:
            raise ValueError("height must be between 1 and 16")
        self._seed, self.height, self.next_leaf = seed, height, next_leaf
        self._levels = _merkle_levels([_h(P_LEAF, _public_hash(seed, i)) for i in range(2 ** height)])

    @property
    def root(self) -> bytes:
        return self._levels[-1][0]

    def sign(self, message: bytes) -> Signature:
        if self.next_leaf >= 2 ** self.height:
            raise RuntimeError("all one-time keys are used")
        leaf = self.next_leaf
        self.next_leaf += 1
        chains = tuple(_advance(_secret(self._seed, leaf, c), leaf, c, 0, d) for c, d in enumerate(_digits(message)))
        path, idx = [], leaf
        for level in self._levels[:-1]:
            path.append(level[idx ^ 1])
            idx //= 2
        return Signature(leaf, chains, tuple(path))


def verify(root: bytes, height: int, message: bytes, sig: Signature) -> bool:
    if len(sig.chains) != LEN or len(sig.path) != height or not 0 <= sig.leaf_index < 2 ** height:
        return False
    if any(len(x) != N for x in sig.chains) or any(len(x) != N for x in sig.path):
        return False
    tops = [_advance(x, sig.leaf_index, c, d, W - 1 - d) for c, (x, d) in enumerate(zip(sig.chains, _digits(message)))]
    node = _h(P_LEAF, _h(P_PK, *tops))
    idx = sig.leaf_index
    for sibling in sig.path:
        node = _h(P_NODE, sibling, node) if idx & 1 else _h(P_NODE, node, sibling)
        idx //= 2
    return node == root


# ---------------------------------------------------------------- authority sets and handovers

@dataclass(frozen=True)
class AuthoritySet:
    epoch: int
    roots_hex: tuple
    threshold: int
    effective_from_s: int

    def canonical(self) -> bytes:
        return json.dumps({"epoch": self.epoch, "roots": sorted(self.roots_hex), "threshold": self.threshold,
                           "effective_from_s": self.effective_from_s}, sort_keys=True, separators=(",", ":")).encode()

    def commitment(self) -> str:
        return hashlib.sha256(self.canonical()).hexdigest()

    def problems(self) -> list:
        out = []
        if len(set(self.roots_hex)) != len(self.roots_hex):
            out.append("duplicate roots")
        if not 1 <= self.threshold <= len(self.roots_hex):
            out.append("threshold must be between 1 and the number of roots")
        if self.epoch < 0 or self.effective_from_s < 0:
            out.append("epoch and effective time must not be negative")
        return out


def handover_message(new_set: AuthoritySet, prev_commitment_hex: str) -> bytes:
    return b"handover/v1|" + prev_commitment_hex.encode() + b"|" + new_set.canonical()


@dataclass(frozen=True)
class Handover:
    new_set: AuthoritySet
    prev_commitment_hex: str
    signatures: tuple          # (root_hex, Signature) pairs


def verify_chain(pinned_genesis_commitment_hex: str, genesis: AuthoritySet, handovers: list, height: int) -> dict:
    # Everything needed is in the arguments. There is no query to any node, so no reply is awaited [design].
    if genesis.commitment() != pinned_genesis_commitment_hex:
        return {"status": "GENESIS_MISMATCH", "epoch": None}
    if genesis.problems():
        return {"status": "BAD_SET", "epoch": None, "detail": genesis.problems()}
    current = genesis
    for ho in handovers:
        nxt = ho.new_set
        if nxt.problems():
            return {"status": "BAD_SET", "epoch": current.epoch, "detail": nxt.problems()}
        if ho.prev_commitment_hex != current.commitment():
            return {"status": "BROKEN_LINK", "epoch": current.epoch}
        if nxt.epoch != current.epoch + 1:
            return {"status": "EPOCH_SKIP", "epoch": current.epoch}
        if nxt.effective_from_s < current.effective_from_s:
            return {"status": "TIME_REGRESSION", "epoch": current.epoch}
        msg = handover_message(nxt, ho.prev_commitment_hex)
        good = set()
        for root_hex, sig in ho.signatures:
            if root_hex in current.roots_hex and root_hex not in good and verify(bytes.fromhex(root_hex), height, msg, sig):
                good.add(root_hex)
        if len(good) < current.threshold:
            return {"status": "INSUFFICIENT_SIGNATURES", "epoch": current.epoch, "valid": len(good), "needed": current.threshold}
        current = nxt
    return {"status": "OK", "epoch": current.epoch, "commitment": current.commitment()}


class ReuseWatch:
    """Append-only record of which message each one-time key signed. A second message under the same key is evidence."""

    def __init__(self) -> None:
        self._seen: dict = {}
        self.evidence: list = []

    def observe(self, root_hex: str, sig: Signature, message: bytes) -> str:
        key = (root_hex, sig.leaf_index)
        digest = hashlib.sha256(message).hexdigest()
        if key not in self._seen:
            self._seen[key] = digest
            return "FRESH"
        if self._seen[key] == digest:
            return "SAME_MESSAGE"
        self.evidence.append({"root": root_hex, "leaf": sig.leaf_index, "first": self._seen[key], "second": digest})
        return "KEY_REUSE_DETECTED"


def bundle_size_bytes(height: int, signatures: int) -> int:
    return signatures * (4 + N * LEN + N * height)


def run_checks() -> list:
    out = []
    seed = lambda tag: hashlib.sha256(b"test seed " + tag).digest()
    s = MerkleSigner(seed(b"a"), 3)
    msgs = [f"message {i}".encode() for i in range(8)]
    sigs = [s.sign(m) for m in msgs]
    out.append(("every leaf signature verifies", all(verify(s.root, 3, m, g) for m, g in zip(msgs, sigs))))
    out.append(("a signature has 67 chains and the stated size", sigs[0].size_bytes() == 4 + 32 * 67 + 32 * 3 and len(sigs[0].chains) == 67))
    out.append(("a changed message fails", not verify(s.root, 3, b"other", sigs[0])))
    bad_chain = Signature(sigs[0].leaf_index, (b"\x00" * 32,) + sigs[0].chains[1:], sigs[0].path)
    out.append(("a changed signature chain fails", not verify(s.root, 3, msgs[0], bad_chain)))
    bad_path = Signature(sigs[0].leaf_index, sigs[0].chains, (b"\x00" * 32,) + sigs[0].path[1:])
    out.append(("a changed authentication path fails", not verify(s.root, 3, msgs[0], bad_path)))
    other = MerkleSigner(seed(b"b"), 3)
    out.append(("another signer's root rejects the signature", not verify(other.root, 3, msgs[0], sigs[0])))
    wrong_leaf = Signature(1, sigs[0].chains, sigs[0].path)
    out.append(("a signature moved to another leaf index fails", not verify(s.root, 3, msgs[0], wrong_leaf)))
    refused = False
    try:
        s.sign(b"one too many")
    except RuntimeError:
        refused = True
    out.append(("exhausted one-time keys are refused", refused))
    out.append(("a short seed is refused", _raises(lambda: MerkleSigner(b"short", 2))))

    clone = MerkleSigner(seed(b"c"), 2)
    first = clone.sign(b"first message")
    lost_state = MerkleSigner(seed(b"c"), 2)
    second = lost_state.sign(b"second message")
    watch = ReuseWatch()
    r1 = watch.observe(clone.root.hex(), first, b"first message")
    r2 = watch.observe(clone.root.hex(), second, b"second message")
    out.append(("both reused-key signatures verify", verify(clone.root, 2, b"first message", first) and verify(clone.root, 2, b"second message", second)))
    out.append(("reuse is detected and recorded", r1 == "FRESH" and r2 == "KEY_REUSE_DETECTED" and len(watch.evidence) == 1))
    out.append(("the same message again is not reuse", watch.observe(clone.root.hex(), first, b"first message") == "SAME_MESSAGE"))

    def make_set(tag: bytes, epoch: int, threshold: int, effective: int, count: int = 3, height: int = 2):
        signers = [MerkleSigner(seed(tag + bytes([i])), height) for i in range(count)]
        return signers, AuthoritySet(epoch, tuple(sg.root.hex() for sg in signers), threshold, effective)

    def make_handover(old_signers, old_set, new_set, who):
        msg = handover_message(new_set, old_set.commitment())
        return Handover(new_set, old_set.commitment(), tuple((old_signers[i].root.hex(), old_signers[i].sign(msg)) for i in who))

    g_signers, g_set = make_set(b"g", 0, 2, 100)
    pinned = g_set.commitment()
    e1_signers, e1_set = make_set(b"e1", 1, 2, 200)
    h1 = make_handover(g_signers, g_set, e1_set, [0, 2])
    out.append(("a two-of-three handover verifies from the pinned genesis", verify_chain(pinned, g_set, [h1], 2)["status"] == "OK"))
    e2_signers, e2_set = make_set(b"e2", 2, 2, 300)
    h2 = make_handover(e1_signers, e1_set, e2_set, [1, 2])
    chain = verify_chain(pinned, g_set, [h1, h2], 2)
    out.append(("a two-epoch chain verifies and reports the final epoch", chain["status"] == "OK" and chain["epoch"] == 2))
    out.append(("a wrong pinned commitment is refused", verify_chain("00" * 32, g_set, [h1], 2)["status"] == "GENESIS_MISMATCH"))

    g2, gs2 = make_set(b"g2", 0, 2, 100)
    lone = make_handover(g2, gs2, e1_set, [0])
    out.append(("one signature of two required is refused", verify_chain(gs2.commitment(), gs2, [lone], 2)["status"] == "INSUFFICIENT_SIGNATURES"))
    g3, gs3 = make_set(b"g3", 0, 2, 100)
    msg = handover_message(e1_set, gs3.commitment())
    dup_sig = g3[0].sign(msg)
    dup = Handover(e1_set, gs3.commitment(), ((g3[0].root.hex(), dup_sig), (g3[0].root.hex(), dup_sig)))
    out.append(("the same root counted twice does not meet the threshold", verify_chain(gs3.commitment(), gs3, [dup], 2)["status"] == "INSUFFICIENT_SIGNATURES"))
    g4, gs4 = make_set(b"g4", 0, 2, 100)
    outsider = MerkleSigner(seed(b"out"), 2)
    msg4 = handover_message(e1_set, gs4.commitment())
    forged = Handover(e1_set, gs4.commitment(), ((g4[0].root.hex(), g4[0].sign(msg4)), (outsider.root.hex(), outsider.sign(msg4))))
    out.append(("a signature from outside the set does not count", verify_chain(gs4.commitment(), gs4, [forged], 2)["status"] == "INSUFFICIENT_SIGNATURES"))

    skip_signers, skip_set = make_set(b"sk", 5, 2, 200)
    g5, gs5 = make_set(b"g5", 0, 2, 100)
    skipped = make_handover(g5, gs5, skip_set, [0, 1])
    out.append(("skipping an epoch is refused", verify_chain(gs5.commitment(), gs5, [skipped], 2)["status"] == "EPOCH_SKIP"))
    g6, gs6 = make_set(b"g6", 0, 2, 500)
    early_signers, early_set = make_set(b"early", 1, 2, 100)
    early = make_handover(g6, gs6, early_set, [0, 1])
    out.append(("an earlier effective time is refused", verify_chain(gs6.commitment(), gs6, [early], 2)["status"] == "TIME_REGRESSION"))
    g7, gs7 = make_set(b"g7", 0, 2, 100)
    n7, ns7 = make_set(b"n7", 1, 2, 200)
    h7 = make_handover(g7, gs7, ns7, [0, 1])
    altered = Handover(AuthoritySet(1, ns7.roots_hex, 1, 200), h7.prev_commitment_hex, h7.signatures)
    out.append(("changing the new set after signing invalidates the handover", verify_chain(gs7.commitment(), gs7, [altered], 2)["status"] == "INSUFFICIENT_SIGNATURES"))
    out.append(("a broken link is detected", verify_chain(gs7.commitment(), gs7, [Handover(ns7, "00" * 32, h7.signatures)], 2)["status"] == "BROKEN_LINK"))
    out.append(("a bad set is refused", verify_chain(AuthoritySet(0, ("a", "a"), 1, 0).commitment(), AuthoritySet(0, ("a", "a"), 1, 0), [], 2)["status"] == "BAD_SET"))
    out.append(("two 10-level signatures are about 5 KB", 4500 < bundle_size_bytes(10, 2) < 5000))
    return out


def _raises(fn) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print("SIZES: one signature at tree height 10 =", bundle_size_bytes(10, 1), "bytes; a two-of-three handover carries two signatures =", bundle_size_bytes(10, 2), "bytes")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
