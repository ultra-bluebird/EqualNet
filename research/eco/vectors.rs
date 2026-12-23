// SPDX-License-Identifier: MIT OR Apache-2.0
// Cross-implementation conformance: every expected value in the vector file was produced by the Python
// implementation (evidence_bundle_v2.py) and independently re-derived by a third implementation.

use evidence_bundle::{
    audit_path, bundle_commitment, encode_record, from_hex, hash_from_hex, leaf_hash, merkle_root, to_hex,
    verify_inclusion, EncodeError, Hash, Value,
};
use serde_json::Value as J;

const VECTORS: &str = include_str!("../vectors/evidence_bundle_vectors.json");

fn doc() -> J {
    serde_json::from_str(VECTORS).expect("the vector file is valid JSON")
}

fn s(v: &J) -> &str {
    v.as_str().expect("a string")
}

fn parse_value(f: &J) -> Value {
    match s(&f["type"]) {
        "null" => Value::Null,
        "bool" => Value::Bool(f["value"].as_bool().expect("a bool")),
        "int" => Value::Int(s(&f["value"]).parse::<i64>().expect("an i64 in decimal")),
        "str" => Value::Str(s(&f["value"]).to_string()),
        "bytes" => Value::Bytes(from_hex(s(&f["value"])).expect("hex")),
        other => panic!("unknown value type {other}"),
    }
}

fn parse_record(r: &J) -> Vec<(String, Value)> {
    r["fields"]
        .as_array()
        .expect("fields")
        .iter()
        .map(|f| (s(&f["name"]).to_string(), parse_value(f)))
        .collect()
}

fn encode_all(records: &J) -> (Vec<Vec<u8>>, Vec<Hash>) {
    let encs: Vec<Vec<u8>> = records
        .as_array()
        .expect("records")
        .iter()
        .map(|r| encode_record(&parse_record(r)).expect("encodable"))
        .collect();
    let leaves: Vec<Hash> = encs.iter().map(|e| leaf_hash(e)).collect();
    (encs, leaves)
}

fn hex_list(v: &J) -> Vec<String> {
    v.as_array().expect("array").iter().map(|x| s(x).to_string()).collect()
}

#[test]
fn bundle_vectors_match_python() {
    let d = doc();
    for item in d["vectors"].as_array().expect("vectors") {
        let id = s(&item["id"]);
        let (encs, leaves) = encode_all(&item["records"]);
        let got_encs: Vec<String> = encs.iter().map(|e| to_hex(e)).collect();
        assert_eq!(got_encs, hex_list(&item["encodings"]), "{id}: encodings");
        let got_leaves: Vec<String> = leaves.iter().map(|h| to_hex(h)).collect();
        assert_eq!(got_leaves, hex_list(&item["leaves"]), "{id}: leaf hashes");
        assert_eq!(to_hex(&merkle_root(&leaves)), s(&item["root"]), "{id}: root");
        assert_eq!(to_hex(&bundle_commitment(s(&item["bundle_id"]), &leaves)), s(&item["commitment"]), "{id}: commitment");
    }
}

#[test]
fn ambiguous_pairs_encode_as_python_does_and_differ() {
    let d = doc();
    for p in d["ambiguity"].as_array().expect("ambiguity") {
        let id = s(&p["id"]);
        let a = encode_record(&parse_record(&p["a"])).expect("encodable");
        let b = encode_record(&parse_record(&p["b"])).expect("encodable");
        assert_eq!(to_hex(&a), s(&p["encoding_a"]), "{id}: a");
        assert_eq!(to_hex(&b), s(&p["encoding_b"]), "{id}: b");
        assert_ne!(a, b, "{id}: must differ");
        assert_ne!(leaf_hash(&a), leaf_hash(&b), "{id}: leaves must differ");
    }
}

#[test]
fn tampering_changes_the_commitment_and_matches_python() {
    let d = doc();
    let base = d["vectors"]
        .as_array()
        .expect("vectors")
        .iter()
        .find(|v| s(&v["id"]) == "V3_three_mixed")
        .expect("base vector");
    for t in d["tamper"].as_array().expect("tamper") {
        let id = s(&t["id"]);
        let bundle_id = if id == "change_bundle_id_only" { "bundle-other-id" } else { "bundle-V3_three_mixed" };
        let (_, leaves) = encode_all(&t["records"]);
        let root = to_hex(&merkle_root(&leaves));
        let commitment = to_hex(&bundle_commitment(bundle_id, &leaves));
        assert_eq!(root, s(&t["root"]), "{id}: root");
        assert_eq!(commitment, s(&t["commitment"]), "{id}: commitment");
        assert_ne!(commitment, s(&base["commitment"]), "{id}: tampering must change the commitment");
        assert_eq!(root != s(&base["root"]), t["root_differs_from_base"].as_bool().expect("bool"), "{id}: root flag");
    }
}

#[test]
fn inclusion_proofs_match_python_and_reject_tampering() {
    let d = doc();
    let v6 = d["vectors"]
        .as_array()
        .expect("vectors")
        .iter()
        .find(|v| s(&v["id"]) == "V6_seven")
        .expect("V6");
    let (_, leaves) = encode_all(&v6["records"]);
    for item in d["inclusion"].as_array().expect("inclusion") {
        let leaf = hash_from_hex(s(&item["leaf"])).expect("32-byte hash");
        let root = hash_from_hex(s(&item["root"])).expect("32-byte hash");
        let path: Vec<Hash> = item["path"]
            .as_array()
            .expect("path")
            .iter()
            .map(|h| hash_from_hex(s(h)).expect("32-byte hash"))
            .collect();
        let index = item["index"].as_u64().expect("index") as usize;
        let size = item["size"].as_u64().expect("size") as usize;
        let expected = item["valid"].as_bool().expect("valid");
        assert_eq!(verify_inclusion(&leaf, index, size, &path, &root), expected, "inclusion index {index}");
        if expected {
            assert_eq!(audit_path(index, &leaves).expect("in range"), path, "audit path for index {index}");
        }
    }
}

#[test]
fn anchors_and_encoding_errors() {
    assert_eq!(to_hex(&merkle_root(&[])), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    assert_eq!(to_hex(&encode_record(&[]).expect("empty record")), "00000000");
    let one = vec![("a".to_string(), Value::Int(1))];
    assert_eq!(
        to_hex(&encode_record(&one).expect("encodable")),
        "000000010000000000000001610000000000000009020000000000000001"
    );
    assert_eq!(encode_record(&[("".to_string(), Value::Null)]), Err(EncodeError::EmptyName));
    let dup = vec![("a".to_string(), Value::Int(1)), ("a".to_string(), Value::Int(2))];
    assert_eq!(encode_record(&dup), Err(EncodeError::DuplicateName("a".to_string())));
}
