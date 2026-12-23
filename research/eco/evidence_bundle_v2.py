# SPDX-License-Identifier: MIT OR Apache-2.0
"""Evidence bundle v2: length-prefixed record encoding with an RFC 6962-style Merkle commitment (SHA-256).

Nothing is stored as files: a bundle is a list of records held in memory; only commitments leave the process.
Encoding (all integers big-endian):
  field(b)  = u64(len(b)) || b
  value     = tag || payload   tag 0x00 null, 0x01 bool (1 byte), 0x02 i64 (8 bytes), 0x03 UTF-8 string, 0x04 bytes
  record    = u32(n_fields) || for each field sorted by name's UTF-8 bytes: field(name) || field(value)
  leaf      = SHA256(0x00 || record)          node = SHA256(0x01 || left || right)
  tree      = RFC 6962 shape: split at the largest power of two below n; empty tree = SHA256("")
  commitment= SHA256(0x02 || u16(2) || field(bundle_id) || u64(n_leaves) || root)
Tier A (assumed). Standard library only. Companion Rust crate: evidence_bundle (edition 2024).
"""
import hashlib, json, os, struct, sys, unittest

VERSION = 2
I64_MIN, I64_MAX = -(2 ** 63), 2 ** 63 - 1


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p)
    return h.digest()


def field(b):
    return struct.pack(">Q", len(b)) + b


def encode_value(v):
    if v is None:
        return b"\x00"
    if isinstance(v, bool):
        return b"\x01" + (b"\x01" if v else b"\x00")
    if isinstance(v, int):
        if not I64_MIN <= v <= I64_MAX:
            raise ValueError("integer outside i64")
        return b"\x02" + struct.pack(">q", v)
    if isinstance(v, str):
        return b"\x03" + v.encode("utf-8")
    if isinstance(v, (bytes, bytearray)):
        return b"\x04" + bytes(v)
    raise TypeError("unsupported value type")


def encode_record(fields):
    """fields: dict or list of (name, value). Names must be unique and non-empty."""
    items = list(fields.items()) if isinstance(fields, dict) else list(fields)
    names = [n for n, _ in items]
    if any(not isinstance(n, str) or n == "" for n in names):
        raise ValueError("field names must be non-empty strings")
    if len(set(names)) != len(names):
        raise ValueError("duplicate field name")
    items.sort(key=lambda kv: kv[0].encode("utf-8"))
    out = struct.pack(">I", len(items))
    for n, v in items:
        out += field(n.encode("utf-8")) + field(encode_value(v))
    return out


def leaf_hash(record_bytes):
    return sha(b"\x00", record_bytes)


def node_hash(left, right):
    return sha(b"\x01", left, right)


def _split(n):
    k = 1
    while k * 2 < n:
        k *= 2
    return k


def merkle_root(hashes):
    n = len(hashes)
    if n == 0:
        return sha(b"")
    if n == 1:
        return hashes[0]
    k = _split(n)
    return node_hash(merkle_root(hashes[:k]), merkle_root(hashes[k:]))


def audit_path(index, hashes):
    n = len(hashes)
    if not 0 <= index < n:
        raise IndexError("leaf index out of range")
    if n == 1:
        return []
    k = _split(n)
    if index < k:
        return audit_path(index, hashes[:k]) + [merkle_root(hashes[k:])]
    return audit_path(index - k, hashes[k:]) + [merkle_root(hashes[:k])]


def verify_inclusion(leaf, index, size, path, root):
    if not 0 <= index < size:
        return False
    fn, sn, r = index, size - 1, leaf
    for p in path:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            r = node_hash(p, r)
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1
                    sn >>= 1
        else:
            r = node_hash(r, p)
        fn >>= 1
        sn >>= 1
    return sn == 0 and r == root


def bundle_commitment(bundle_id, hashes):
    return sha(b"\x02", struct.pack(">H", VERSION), field(bundle_id.encode("utf-8")), struct.pack(">Q", len(hashes)), merkle_root(hashes))


def commit(bundle_id, records):
    encs = [encode_record(r) for r in records]
    leaves = [leaf_hash(e) for e in encs]
    return {"encodings": encs, "leaves": leaves, "root": merkle_root(leaves), "commitment": bundle_commitment(bundle_id, leaves)}


def _jv(v):
    if v is None:
        return {"type": "null", "value": None}
    if isinstance(v, bool):
        return {"type": "bool", "value": v}
    if isinstance(v, int):
        return {"type": "int", "value": str(v)}
    if isinstance(v, str):
        return {"type": "str", "value": v}
    return {"type": "bytes", "value": bytes(v).hex()}


def _pv(d):
    t, v = d["type"], d["value"]
    return {"null": lambda: None, "bool": lambda: bool(v), "int": lambda: int(v), "str": lambda: v, "bytes": lambda: bytes.fromhex(v)}[t]()


def records_to_json(records):
    return [{"fields": [dict(name=n, **_jv(v)) for n, v in (r.items() if isinstance(r, dict) else r)]} for r in records]


def records_from_json(js):
    return [[(f["name"], _pv(f)) for f in r["fields"]] for r in js]


FIXTURES = {
    "V0_empty": [],
    "V1_single": [{"a": "x"}],
    "V2_two": [{"a": "x"}, {"b": 7}],
    "V3_three_mixed": [{"qa": "ok", "value": 42, "ts": "2026-12-23T12:00:00-07:00"}, {"flag": True, "note": None}, {"blob": b"\x00\xff\x10"}],
    "V4_five_unicode": [{"temp\u00e9rature": "\u00b0C"}, {"unit": "\u03bcg/L"}, {"cactus": "\U0001f335"}, {"k": ""}, {"empty": b""}],
    "V5_int_extremes": [{"min": I64_MIN}, {"max": I64_MAX}, {"zero": 0}, {"neg": -1}],
    "V6_seven": [{"i": i} for i in range(7)],
    "V7_eight": [{"i": i} for i in range(8)],
}


def build_vectors():
    out = {"spec": "evidence-bundle-v2", "version": VERSION, "vectors": [], "ambiguity": [], "tamper": [], "inclusion": []}
    for vid, recs in FIXTURES.items():
        c = commit("bundle-" + vid, recs)
        out["vectors"].append({"id": vid, "bundle_id": "bundle-" + vid, "records": records_to_json(recs), "encodings": [e.hex() for e in c["encodings"]],
                               "leaves": [h.hex() for h in c["leaves"]], "root": c["root"].hex(), "commitment": c["commitment"].hex()})
    pairs = [("split_names_vs_values", {"ab": "c"}, {"a": "bc"}), ("string_vs_int", {"a": "1"}, {"a": 1}), ("string_vs_bytes", {"a": "x"}, {"a": b"x"}),
             ("name_value_swap", {"x": "a"}, {"a": "x"}), ("null_vs_empty_string", {"a": None}, {"a": ""}), ("bool_vs_int", {"a": True}, {"a": 1})]
    for pid, a, b in pairs:
        ea, eb = encode_record(a), encode_record(b)
        out["ambiguity"].append({"id": pid, "a": records_to_json([a])[0], "b": records_to_json([b])[0], "encoding_a": ea.hex(), "encoding_b": eb.hex(), "leaf_a": leaf_hash(ea).hex(), "leaf_b": leaf_hash(eb).hex(), "must_differ": True})
    base = FIXTURES["V3_three_mixed"]
    muts = {
        "change_value": [dict(base[0], value=43), base[1], base[2]],
        "reorder_records": [base[1], base[0], base[2]],
        "drop_last": base[:2],
        "duplicate_last": base + [base[2]],
        "append_empty_record": base + [{}],
        "type_change_same_payload": [dict(base[0], qa=b"ok"), base[1], base[2]],
        "rename_field": [{("qa2" if k == "qa" else k): v for k, v in base[0].items()}, base[1], base[2]],
    }
    ref = commit("bundle-V3_three_mixed", base)
    for mid, recs in muts.items():
        c = commit("bundle-V3_three_mixed", recs)
        out["tamper"].append({"id": mid, "base": "V3_three_mixed", "records": records_to_json(recs), "root": c["root"].hex(), "commitment": c["commitment"].hex(),
                              "root_differs_from_base": c["root"] != ref["root"], "commitment_differs_from_base": c["commitment"] != ref["commitment"]})
    c = commit("bundle-other-id", base)
    out["tamper"].append({"id": "change_bundle_id_only", "base": "V3_three_mixed", "records": records_to_json(base), "root": c["root"].hex(), "commitment": c["commitment"].hex(),
                          "root_differs_from_base": c["root"] != ref["root"], "commitment_differs_from_base": c["commitment"] != ref["commitment"]})
    c6 = commit("bundle-V6_seven", FIXTURES["V6_seven"])
    for i in range(7):
        out["inclusion"].append({"vector": "V6_seven", "index": i, "size": 7, "path": [h.hex() for h in audit_path(i, c6["leaves"])], "leaf": c6["leaves"][i].hex(), "root": c6["root"].hex(), "valid": True})
    p3 = audit_path(3, c6["leaves"])
    bad = [("wrong_index", 4, c6["leaves"][3], p3), ("wrong_leaf", 3, c6["leaves"][4], p3), ("truncated_path", 3, c6["leaves"][3], p3[:-1]), ("extended_path", 3, c6["leaves"][3], p3 + [p3[0]]),
           ("flipped_path_bit", 3, c6["leaves"][3], [bytes([p3[0][0] ^ 1]) + p3[0][1:]] + p3[1:])]
    for rid, idx, leaf, path in bad:
        out["inclusion"].append({"vector": "V6_seven", "index": idx, "size": 7, "path": [h.hex() for h in path], "leaf": leaf.hex(), "root": c6["root"].hex(), "valid": False, "reason": rid})
    return out


class Tests(unittest.TestCase):
    def test_known_anchor_empty_tree_is_sha256_of_empty_string(self):
        self.assertEqual(merkle_root([]).hex(), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")

    def test_encoding_is_length_prefixed_and_sorted(self):
        self.assertEqual(encode_record({"b": "y", "a": "x"}), encode_record([("a", "x"), ("b", "y")]))
        self.assertEqual(encode_record({}).hex(), "00000000")
        self.assertEqual(encode_record({"a": 1}).hex(), "00000001" + "0000000000000001" + "61" + "0000000000000009" + "02" + "0000000000000001")

    def test_ambiguous_pairs_encode_differently(self):
        for p in build_vectors()["ambiguity"]:
            self.assertNotEqual(p["encoding_a"], p["encoding_b"])
            self.assertNotEqual(p["leaf_a"], p["leaf_b"])

    def test_every_tamper_changes_root_or_commitment(self):
        for t in build_vectors()["tamper"]:
            self.assertTrue(t["commitment_differs_from_base"], t["id"])
            if t["id"] != "change_bundle_id_only":
                self.assertTrue(t["root_differs_from_base"], t["id"])

    def test_leaf_and_node_domains_do_not_collide(self):
        a, b = leaf_hash(encode_record({"i": 1})), leaf_hash(encode_record({"i": 2}))
        node = node_hash(a, b)
        self.assertNotEqual(node, leaf_hash(a + b))
        self.assertNotEqual(merkle_root([a, b]), merkle_root([leaf_hash(a + b)]))

    def test_inclusion_proofs_round_trip_for_all_sizes_and_reject_tampering(self):
        for n in range(1, 40):
            leaves = [leaf_hash(encode_record({"i": i})) for i in range(n)]
            root = merkle_root(leaves)
            for i in range(n):
                path = audit_path(i, leaves)
                self.assertTrue(verify_inclusion(leaves[i], i, n, path, root))
                if n > 1:
                    self.assertFalse(verify_inclusion(leaves[(i + 1) % n], i, n, path, root))
                    self.assertFalse(verify_inclusion(leaves[i], i, n, path + [leaves[0]], root))

    def test_validation(self):
        for bad in ({"": 1}, [("a", 1), ("a", 2)]):
            with self.assertRaises(ValueError):
                encode_record(bad)
        with self.assertRaises(ValueError):
            encode_record({"a": 2 ** 63})
        with self.assertRaises(TypeError):
            encode_record({"a": 1.5})

    def test_vectors_regenerate_identically(self):
        self.assertEqual(json.dumps(build_vectors(), sort_keys=True), json.dumps(build_vectors(), sort_keys=True))
        v = build_vectors()
        for item in v["vectors"]:
            recs = records_from_json(item["records"])
            c = commit(item["bundle_id"], recs)
            self.assertEqual(c["commitment"].hex(), item["commitment"])


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "vectors":
        print(json.dumps(build_vectors(), indent=1, sort_keys=True))
    else:
        unittest.main()
