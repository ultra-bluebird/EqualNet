# SPDX-License-Identifier: MIT OR Apache-2.0
"""Append-only commitment ledger (off-chain transparency log) versus an overwrite-by-key registry.

Old design (modelled from the supplied description): records are stored by key, a later write replaces the earlier
one, and any caller may write. New design: entries are only appended; an update is a new entry that names the entry
it supersedes; the log head is the RFC 6962 Merkle root over entries (reusing evidence_bundle_v2); anyone holding an
earlier head can demand a consistency proof, so rewriting history is detectable. Appending needs an authorised
appender with an HMAC tag. Entries hold only opaque identifiers and commitments (no payloads), so no new data is
collected. The head can be anchored by publishing (size, root) anywhere public; this module never touches a network.
Tier A (assumed). Standard library only.
"""
import copy, datetime, hashlib, hmac, json, sys, unittest
import evidence_bundle_v2 as EB

ALLOWED_FIELDS = ("entry_type", "subject_id", "commitment_sha256", "supersedes", "observed_at", "schema_version", "appender_id")
ENTRY_TYPES = ("commitment", "supersede", "revocation_notice")


class OverwritingRegistry:
    """Model of the supplied design: key -> record, last write wins, no access control."""

    def __init__(self):
        self.records = {}

    def set(self, key, value, caller="anyone"):
        self.records[key] = value

    def commitment(self):
        leaves = [EB.leaf_hash(EB.encode_record({"key": k, "value": v})) for k, v in sorted(self.records.items())]
        return EB.merkle_root(leaves)


def _aware(ts):
    try:
        d = datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return False
    return d.tzinfo is not None and d.utcoffset() is not None


def consistency_proof(m, hashes):
    n = len(hashes)
    if not 0 < m <= n:
        raise ValueError("need 0 < m <= n")
    if m == n:
        return []

    def sub(mm, d, b):
        nn = len(d)
        if mm == nn:
            return [] if b else [EB.merkle_root(d)]
        k = EB._split(nn)
        if mm <= k:
            return sub(mm, d[:k], b) + [EB.merkle_root(d[k:])]
        return sub(mm - k, d[k:], False) + [EB.merkle_root(d[:k])]
    return sub(m, hashes, True)


def verify_consistency(m, n, first_root, second_root, proof):
    if not 0 < m <= n:
        return False
    if m == n:
        return proof == [] and first_root == second_root
    if not proof:
        return False
    proof = list(proof)
    if m & (m - 1) == 0:
        proof = [first_root] + proof
    fn, sn = m - 1, n - 1
    while fn & 1:
        fn >>= 1
        sn >>= 1
    fr = sr = proof[0]
    for c in proof[1:]:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            fr, sr = EB.node_hash(c, fr), EB.node_hash(c, sr)
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1
                    sn >>= 1
        else:
            sr = EB.node_hash(sr, c)
        fn >>= 1
        sn >>= 1
    return fr == first_root and sr == second_root and sn == 0


def auth_tag(key, leaf, appender_id):
    return hmac.new(key, leaf + appender_id.encode("utf-8"), hashlib.sha256).digest()


class AppendOnlyLog:
    def __init__(self, appender_keys):
        if not appender_keys:
            raise ValueError("declare at least one authorised appender")
        self._keys = dict(appender_keys)
        self._entries, self._leaves, self._superseded = [], [], set()

    @staticmethod
    def check_entry(entry):
        extra = sorted(set(entry) - set(ALLOWED_FIELDS))
        if extra:
            raise ValueError("fields not allowed (no new data collection): " + ",".join(extra))
        for f in ("entry_type", "subject_id", "commitment_sha256", "observed_at", "schema_version", "appender_id"):
            if entry.get(f) in (None, ""):
                raise ValueError("missing field: " + f)
        if entry["entry_type"] not in ENTRY_TYPES:
            raise ValueError("entry_type not recognised")
        c = entry["commitment_sha256"]
        if not (isinstance(c, str) and len(c) == 64 and all(x in "0123456789abcdef" for x in c)):
            raise ValueError("commitment_sha256 must be 64 lowercase hex characters")
        if not _aware(entry["observed_at"]):
            raise ValueError("observed_at must be a timezone-aware timestamp")
        sup = entry.get("supersedes")
        if (entry["entry_type"] == "supersede") != (sup is not None):
            raise ValueError("supersedes is required for, and only for, supersede entries")

    def append(self, entry, tag):
        self.check_entry(entry)
        aid = entry["appender_id"]
        if aid not in self._keys:
            raise PermissionError("appender not authorised")
        rec = {k: v for k, v in entry.items() if v is not None}
        leaf = EB.leaf_hash(EB.encode_record(rec))
        if not hmac.compare_digest(tag, auth_tag(self._keys[aid], leaf, aid)):
            raise PermissionError("authentication tag does not match")
        sup = entry.get("supersedes")
        if sup is not None:
            if not isinstance(sup, int) or not 0 <= sup < len(self._entries):
                raise ValueError("supersedes must name an existing entry")
            if sup in self._superseded:
                raise ValueError("entry already superseded: forks are refused")
            if self._entries[sup]["subject_id"] != entry["subject_id"]:
                raise ValueError("a supersede entry must keep the same subject_id")
            self._superseded.add(sup)
        self._entries.append(rec)
        self._leaves.append(leaf)
        return len(self._entries) - 1

    def head(self):
        return {"size": len(self._leaves), "root": EB.merkle_root(self._leaves)}

    def entries(self):
        return copy.deepcopy(self._entries)

    def current_for(self, subject_id):
        cand = [i for i, e in enumerate(self._entries) if e["subject_id"] == subject_id and i not in self._superseded]
        return cand[0] if len(cand) == 1 else None

    def inclusion_proof(self, index):
        return EB.audit_path(index, self._leaves)

    def consistency_proof(self, m):
        return consistency_proof(m, self._leaves)

    def audit(self, published_heads):
        """published_heads: list of {size, root} taken earlier. True only if every one is a prefix commitment of the current log."""
        for h in published_heads:
            if h["size"] > len(self._leaves) or EB.merkle_root(self._leaves[:h["size"]]) != h["root"]:
                return False
        return True


def sign(key, entry):
    rec = {k: v for k, v in entry.items() if v is not None}
    return auth_tag(key, EB.leaf_hash(EB.encode_record(rec)), entry["appender_id"])


def entry(i, subject="S1", etype="commitment", supersedes=None, appender="A1"):
    return {"entry_type": etype, "subject_id": subject, "commitment_sha256": hashlib.sha256(("c%d" % i).encode()).hexdigest(), "supersedes": supersedes,
            "observed_at": "2026-12-23T12:00:00-07:00", "schema_version": "2", "appender_id": appender}


KEYS = {"A1": b"k" * 32, "A2": b"j" * 32}


class Tests(unittest.TestCase):
    def test_old_design_loses_the_prior_commitment_after_an_overwrite_and_has_no_access_control(self):
        reg = OverwritingRegistry()
        reg.set("unit-1", "record-v1", caller="stranger")
        before = reg.commitment()
        reg.set("unit-1", "record-v2", caller="another stranger")
        after = reg.commitment()
        self.assertNotEqual(before, after)
        self.assertEqual(reg.records["unit-1"], "record-v2")
        self.assertNotIn("record-v1", reg.records.values())
        self.assertFalse(reg.commitment() == before, "the registry can no longer reproduce or prove its earlier commitment")

    def test_new_design_keeps_the_prior_commitment_provable_after_an_update(self):
        log = AppendOnlyLog(KEYS)
        e0 = entry(0)
        log.append(e0, sign(KEYS["A1"], e0))
        old = log.head()
        e1 = entry(1, etype="supersede", supersedes=0)
        log.append(e1, sign(KEYS["A1"], e1))
        new = log.head()
        self.assertNotEqual(old["root"], new["root"])
        self.assertEqual(log.entries()[0]["commitment_sha256"], e0["commitment_sha256"])
        self.assertTrue(verify_consistency(old["size"], new["size"], old["root"], new["root"], log.consistency_proof(old["size"])))
        self.assertEqual(log.current_for("S1"), 1)
        self.assertTrue(log.audit([old, new]))

    def test_rewriting_history_is_detected(self):
        log = AppendOnlyLog(KEYS)
        for i in range(5):
            e = entry(i, subject="S%d" % i)
            log.append(e, sign(KEYS["A1"], e))
        published = [log.head()]
        log._leaves[2] = EB.leaf_hash(EB.encode_record({"forged": "entry"}))
        self.assertFalse(log.audit(published))

    def test_consistency_proofs_verify_for_all_prefixes_and_reject_corruption(self):
        leaves = [EB.leaf_hash(EB.encode_record({"i": i})) for i in range(33)]
        for n in range(1, 34):
            for m in range(1, n + 1):
                proof = consistency_proof(m, leaves[:n])
                fr, sr = EB.merkle_root(leaves[:m]), EB.merkle_root(leaves[:n])
                self.assertTrue(verify_consistency(m, n, fr, sr, proof), (m, n))
                if proof:
                    bad = [bytes([proof[0][0] ^ 1]) + proof[0][1:]] + proof[1:]
                    self.assertFalse(verify_consistency(m, n, fr, sr, bad), (m, n))
                    wrong = bytes([sr[0] ^ 1]) + sr[1:]
                    self.assertFalse(verify_consistency(m, n, fr, wrong, proof), (m, n))

    def test_access_control_and_no_new_data_collection(self):
        log = AppendOnlyLog(KEYS)
        e = entry(0)
        with self.assertRaises(PermissionError):
            log.append(e, b"\x00" * 32)
        with self.assertRaises(PermissionError):
            log.append(dict(e, appender_id="intruder"), sign(KEYS["A1"], e))
        extra = dict(e, home_address="x")
        with self.assertRaises(ValueError):
            log.append(extra, sign(KEYS["A1"], e))
        with self.assertRaises(ValueError):
            log.append(dict(e, observed_at="2026-12-23T12:00:00"), sign(KEYS["A1"], e))

    def test_forks_and_cross_subject_supersedes_are_refused(self):
        log = AppendOnlyLog(KEYS)
        a, b = entry(0, "S1"), entry(1, "S2")
        log.append(a, sign(KEYS["A1"], a))
        log.append(b, sign(KEYS["A1"], b))
        s1 = entry(2, "S1", "supersede", 0)
        log.append(s1, sign(KEYS["A1"], s1))
        s2 = entry(3, "S1", "supersede", 0)
        with self.assertRaises(ValueError):
            log.append(s2, sign(KEYS["A1"], s2))
        s3 = entry(4, "S1", "supersede", 1)
        with self.assertRaises(ValueError):
            log.append(s3, sign(KEYS["A1"], s3))

    def test_returned_entries_are_copies(self):
        log = AppendOnlyLog(KEYS)
        e = entry(0)
        log.append(e, sign(KEYS["A1"], e))
        got = log.entries()
        got[0]["commitment_sha256"] = "0" * 64
        self.assertNotEqual(log.entries()[0]["commitment_sha256"], "0" * 64)


if __name__ == "__main__":
    unittest.main()
