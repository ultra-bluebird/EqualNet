#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Append-only archive with Merkle commitments, supersession without erasure, algorithm agility,
# and a renewal path across hash transitions.
# Labels: [established] standard construction, [assumption], [design] proposal.
# The tree hash follows the RFC 6962 / RFC 9162 construction: leaf = H(0x00 || data),
# node = H(0x01 || left || right), split at the largest power of two below n.
# Project rule: commitments use SHA-256. A second algorithm is a design proposal and is used only
# when a caller names it explicitly and the owner approves it.

from __future__ import annotations

import hashlib
import json
import math

ALGORITHMS = {"sha256": hashlib.sha256, "sha3_256": hashlib.sha3_256}


class Hasher:
    def __init__(self, alg: str = "sha256") -> None:
        if alg not in ALGORITHMS:
            raise ValueError(f"unsupported algorithm {alg!r}")
        self.alg = alg
        self.count = 0

    def _h(self, data: bytes) -> bytes:
        self.count += 1
        return ALGORITHMS[self.alg](data).digest()

    def empty(self) -> bytes:
        return self._h(b"")

    def leaf(self, data: bytes) -> bytes:
        return self._h(b"\x00" + data)

    def node(self, left: bytes, right: bytes) -> bytes:
        return self._h(b"\x01" + left + right)

    def raw(self, data: bytes) -> bytes:
        return self._h(data)


def _split(n: int) -> int:
    k = 1
    while k * 2 < n:
        k *= 2
    return k


def mth(h: Hasher, d: list[bytes]) -> bytes:
    n = len(d)
    if n == 0:
        return h.empty()
    if n == 1:
        return h.leaf(d[0])
    k = _split(n)
    return h.node(mth(h, d[:k]), mth(h, d[k:]))


def audit_path(h: Hasher, m: int, d: list[bytes]) -> list[bytes]:
    n = len(d)
    if not 0 <= m < n:
        raise ValueError("leaf index out of range")
    if n == 1:
        return []
    k = _split(n)
    if m < k:
        return audit_path(h, m, d[:k]) + [mth(h, d[k:])]
    return audit_path(h, m - k, d[k:]) + [mth(h, d[:k])]


def _subproof(h: Hasher, m: int, d: list[bytes], complete: bool) -> list[bytes]:
    n = len(d)
    if m == n:
        return [] if complete else [mth(h, d)]
    k = _split(n)
    if m <= k:
        return _subproof(h, m, d[:k], complete) + [mth(h, d[k:])]
    return _subproof(h, m - k, d[k:], False) + [mth(h, d[:k])]


def consistency_proof(h: Hasher, m: int, d: list[bytes]) -> list[bytes]:
    if not 0 < m <= len(d):
        raise ValueError("m must be between 1 and the tree size")
    return _subproof(h, m, d, True)


def verify_inclusion(h: Hasher, index: int, size: int, data: bytes, path: list[bytes], root: bytes) -> bool:
    if not 0 <= index < size:
        return False
    fn, sn = index, size - 1
    r = h.leaf(data)
    for p in path:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            r = h.node(p, r)
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1
                    sn >>= 1
        else:
            r = h.node(r, p)
        fn >>= 1
        sn >>= 1
    return sn == 0 and r == root


def verify_consistency(h: Hasher, first: int, second: int, first_root: bytes,
                       second_root: bytes, proof: list[bytes]) -> bool:
    if not 0 < first <= second:
        return False
    if first == second:
        return not proof and first_root == second_root
    path = list(proof)
    if first & (first - 1) == 0:
        path = [first_root] + path
    if not path:
        return False
    fn, sn = first - 1, second - 1
    while fn & 1:
        fn >>= 1
        sn >>= 1
    fr = sr = path[0]
    for c in path[1:]:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            fr = h.node(c, fr)
            sr = h.node(c, sr)
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1
                    sn >>= 1
        else:
            sr = h.node(sr, c)
        fn >>= 1
        sn >>= 1
    return fr == first_root and sr == second_root and sn == 0


def canonical(entry: dict) -> bytes:
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


class Archive:
    """Entries are stored as canonical bytes. There is no delete or edit method."""

    def __init__(self, alg: str = "sha256") -> None:
        self.h = Hasher(alg)
        self._entries: list[bytes] = []
        self._superseded_by: dict[int, int] = {}
        self._checkpoints: list[dict] = []
        self._signatures: list[list[dict]] = []

    @property
    def alg(self) -> str:
        return self.h.alg

    def __len__(self) -> int:
        return len(self._entries)

    def entry(self, index: int) -> dict:
        return json.loads(self._entries[index].decode("utf-8"))

    def _append(self, entry: dict) -> int:
        self._entries.append(canonical(entry))
        return len(self._entries) - 1

    def append_record(self, body: dict) -> int:
        return self._append({"v": 1, "seq": len(self._entries), "type": "record", "body": body})

    def entry_hash_hex(self, index: int) -> str:
        return self.h.raw(self._entries[index]).hex()

    def append_supersession(self, target: int, justification: str, replacement: dict,
                            effective_from: str) -> int:
        if not 0 <= target < len(self._entries):
            raise ValueError("target does not exist")
        if target in self._superseded_by:
            raise ValueError("target is already superseded; supersede its current successor")
        if not justification or not justification.strip():
            raise ValueError("a justification is required")
        index = self._append({"v": 1, "seq": len(self._entries), "type": "supersession",
                              "target": target, "target_hash": self.entry_hash_hex(target),
                              "justification": justification, "effective_from": effective_from,
                              "body": replacement})
        self._superseded_by[target] = index
        return index

    def current(self) -> list[int]:
        return [i for i in range(len(self._entries)) if i not in self._superseded_by]

    def history(self, index: int) -> list[int]:
        chain = [index]
        while chain[-1] in self._superseded_by:
            chain.append(self._superseded_by[chain[-1]])
        return chain

    def root(self, size: int | None = None) -> bytes:
        n = len(self._entries) if size is None else size
        return mth(self.h, self._entries[:n])

    def checkpoint(self) -> int:
        cp = {"size": len(self._entries), "alg": self.alg, "root": self.root().hex()}
        self._checkpoints.append(cp)
        self._signatures.append([])
        return len(self._checkpoints) - 1

    def checkpoint_info(self, i: int) -> dict:
        return dict(self._checkpoints[i])

    def attach_signature(self, cp_index: int, sig_alg: str, key_id: str, signature_hex: str) -> None:
        self._signatures[cp_index].append({"alg": sig_alg, "key": key_id, "sig": signature_hex})

    def signature_policy_met(self, cp_index: int, verifiers: dict, require: int) -> bool:
        # Injected verifiers keep this module free of any signature primitive.
        message = canonical(self._checkpoints[cp_index])
        good = 0
        for s in self._signatures[cp_index]:
            fn = verifiers.get(s["alg"])
            if fn is not None and fn(message, s["key"], bytes.fromhex(s["sig"])):
                good += 1
        return good >= require

    def inclusion(self, index: int, size: int | None = None) -> list[bytes]:
        n = len(self._entries) if size is None else size
        return audit_path(self.h, index, self._entries[:n])

    def consistency(self, old_size: int, new_size: int | None = None) -> list[bytes]:
        n = len(self._entries) if new_size is None else new_size
        return consistency_proof(self.h, old_size, self._entries[:n])

    def verify_integrity(self) -> bool:
        for cp in self._checkpoints:
            if cp["alg"] != self.alg or self.root(cp["size"]).hex() != cp["root"]:
                return False
        for target, succ in self._superseded_by.items():
            e = self.entry(succ)
            if e["type"] != "supersession" or e["target"] != target or e["target_hash"] != self.entry_hash_hex(target):
                return False
        return True

    def renew(self, new_alg: str) -> tuple["Archive", int, int]:
        # Re-commit the same entry bytes under a new hash. The old archive records the new root in a
        # transition entry, and the same entry is carried into the new archive.
        # Valid only while the old algorithm still holds. Run it before a break, not after.
        fresh = Archive(new_alg)
        fresh._entries = list(self._entries)
        fresh._superseded_by = dict(self._superseded_by)
        n = len(self._entries)
        body = {"new_alg": new_alg, "new_root": fresh.root().hex(), "size": n,
                "old_alg": self.alg, "old_root": self.root().hex()}
        old_idx = self._append({"v": 1, "seq": n, "type": "transition", "body": body})
        fresh._entries.append(self._entries[old_idx])
        return fresh, n, old_idx


def cost_table(sizes: list[int], alg: str = "sha256") -> list[dict]:
    rows = []
    for n in sizes:
        data = [f"entry-{i}".encode() for i in range(n)]
        h = Hasher(alg)
        root = mth(h, data)
        idx = n // 2
        path = audit_path(h, idx, data)
        h.count = 0
        ok = verify_inclusion(h, idx, n, data[idx], path, root)
        digest = ALGORITHMS[alg]().digest_size
        rows.append({"entries": n, "merkle_proof_hashes": len(path), "merkle_verify_hashes": h.count,
                     "merkle_proof_bytes": len(path) * digest, "chain_verify_hashes": n,
                     "verified": ok})
    return rows


def run_checks() -> list[tuple[str, bool]]:
    out = []
    h = Hasher()
    out.append(("empty root is SHA-256 of empty input",
                mth(h, []).hex() == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"))
    ok_inc = ok_con = True
    tamper_ok = True
    for n in range(1, 34):
        d = [f"leaf-{i}".encode() for i in range(n)]
        root = mth(h, d)
        for i in range(n):
            p = audit_path(h, i, d)
            ok_inc &= verify_inclusion(h, i, n, d[i], p, root)
            tamper_ok &= not verify_inclusion(h, i, n, b"tampered", p, root)
            if n > 1:
                tamper_ok &= not verify_inclusion(h, (i + 1) % n, n, d[i], p, root) or ((i + 1) % n == i)
        for m in range(1, n + 1):
            pr = consistency_proof(h, m, d)
            ok_con &= verify_consistency(h, m, n, mth(h, d[:m]), root, pr)
            if m < n:
                tamper_ok &= not verify_consistency(h, m, n, mth(h, d[:m]), mth(h, d[:-1] + [b"x"]), pr)
    out.append(("inclusion proofs verify for sizes 1 to 33", ok_inc))
    out.append(("consistency proofs verify for all pairs up to 33", ok_con))
    out.append(("tampered data and roots are rejected", tamper_ok))

    a = Archive()
    r0 = a.append_record({"claim": "first"})
    r1 = a.append_record({"claim": "second"})
    cp0 = a.checkpoint()
    s = a.append_supersession(r0, "corrected volume figure", {"claim": "first, corrected"}, "epoch-2")
    out.append(("superseded entry stays in the archive", len(a) == 3 and a.entry(r0)["body"] == {"claim": "first"}))
    out.append(("current view hides the superseded entry", a.current() == [r1, s]))
    out.append(("history follows the chain", a.history(r0) == [r0, s]))
    refused = False
    try:
        a.append_supersession(r0, "again", {}, "epoch-3")
    except ValueError:
        refused = True
    out.append(("superseding an already superseded entry is refused", refused))
    refused = False
    try:
        a.append_supersession(r1, "  ", {}, "epoch-3")
    except ValueError:
        refused = True
    out.append(("empty justification is refused", refused))
    out.append(("archive has no delete or edit method",
                not any(hasattr(a, n) for n in ("delete", "remove", "pop", "edit", "update"))))
    cp1 = a.checkpoint()
    old = a.checkpoint_info(cp0)
    new = a.checkpoint_info(cp1)
    out.append(("checkpoint consistency verifies",
                verify_consistency(a.h, old["size"], new["size"], bytes.fromhex(old["root"]),
                                   bytes.fromhex(new["root"]), a.consistency(old["size"]))))
    out.append(("integrity check passes", a.verify_integrity()))
    a._entries[0] = a._entries[0].replace(b"first", b"forged")
    out.append(("integrity check catches a changed entry", not a.verify_integrity()))

    b = Archive()
    for i in range(5):
        b.append_record({"i": i})
    fresh, n, idx = b.renew("sha3_256")
    tr = b.entry(idx)["body"]
    out.append(("transition entry commits the new root", tr["new_root"] == fresh.root(n).hex() and tr["size"] == 5))
    out.append(("old and new archives hold identical entries", [fresh._entries[i] == b._entries[i] for i in range(6)] == [True] * 6))
    out.append(("new archive uses the new algorithm", fresh.alg == "sha3_256" and fresh.root() != b.root()))

    x = canonical({"b": 1, "a": 2})
    y = canonical({"a": 2, "b": 1})
    out.append(("canonical encoding ignores key order", x == y))

    c = Archive()
    c.append_record({"k": 1})
    k = c.checkpoint()
    c.attach_signature(k, "alg-one", "key-1", "00ff")
    ok1 = c.signature_policy_met(k, {"alg-one": lambda m, key, sig: sig == b"\x00\xff"}, 1)
    ok2 = c.signature_policy_met(k, {"alg-one": lambda m, key, sig: False}, 1)
    out.append(("signature policy uses injected verifiers", ok1 and not ok2))

    rows = cost_table([16, 256, 4096])
    out.append(("merkle verification grows with log n", all(r["verified"] for r in rows)
                and rows[-1]["merkle_verify_hashes"] <= 13 and rows[-1]["chain_verify_hashes"] == 4096))
    return out


def main() -> int:
    failures = [n for n, ok in run_checks() if not ok]
    print("COST: Merkle inclusion proof versus linear hash chain (SHA-256)")
    for r in cost_table([16, 256, 4096, 65536]):
        print(f"  n={r['entries']}: proof {r['merkle_proof_hashes']} hashes ({r['merkle_proof_bytes']} bytes), "
              f"verify {r['merkle_verify_hashes']} hashes versus chain {r['chain_verify_hashes']}")
    print("all checks passed" if not failures else "failed: " + "; ".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
