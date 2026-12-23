// SPDX-License-Identifier: MIT OR Apache-2.0
//! Evidence bundle v2: length-prefixed record encoding with an RFC 6962-style Merkle commitment.
//!
//! Encoding (all integers big-endian):
//! * `field(b)` = u64 length || bytes
//! * value = tag || payload: 0x00 null, 0x01 bool (1 byte), 0x02 i64 (8 bytes), 0x03 UTF-8 string, 0x04 bytes
//! * record = u32 field count || fields sorted by the name's UTF-8 bytes, each `field(name) || field(value)`
//! * leaf = SHA-256(0x00 || record); node = SHA-256(0x01 || left || right); empty tree = SHA-256("")
//! * tree shape: split at the largest power of two below n (RFC 6962)
//! * commitment = SHA-256(0x02 || u16(2) || field(bundle_id) || u64(n_leaves) || root)
//!
//! Tier A (assumed). SHA-256 is used only for commitments. Nothing here touches files or the network.

use sha2::{Digest, Sha256};

pub const VERSION: u16 = 2;
pub type Hash = [u8; 32];

const LEAF_PREFIX: &[u8] = &[0x00];
const NODE_PREFIX: &[u8] = &[0x01];
const BUNDLE_PREFIX: &[u8] = &[0x02];

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Value {
    Null,
    Bool(bool),
    Int(i64),
    Str(String),
    Bytes(Vec<u8>),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum EncodeError {
    EmptyName,
    DuplicateName(String),
    TooManyFields,
}

fn sha256(parts: &[&[u8]]) -> Hash {
    let mut hasher = Sha256::new();
    for part in parts {
        hasher.update(*part);
    }
    hasher.finalize().into()
}

fn put_field(out: &mut Vec<u8>, bytes: &[u8]) {
    out.extend_from_slice(&(bytes.len() as u64).to_be_bytes());
    out.extend_from_slice(bytes);
}

fn encode_value(value: &Value) -> Vec<u8> {
    match value {
        Value::Null => vec![0x00],
        Value::Bool(b) => vec![0x01, u8::from(*b)],
        Value::Int(i) => {
            let mut out = vec![0x02];
            out.extend_from_slice(&i.to_be_bytes());
            out
        }
        Value::Str(s) => {
            let mut out = vec![0x03];
            out.extend_from_slice(s.as_bytes());
            out
        }
        Value::Bytes(b) => {
            let mut out = vec![0x04];
            out.extend_from_slice(b);
            out
        }
    }
}

pub fn encode_record(fields: &[(String, Value)]) -> Result<Vec<u8>, EncodeError> {
    if fields.iter().any(|(name, _)| name.is_empty()) {
        return Err(EncodeError::EmptyName);
    }
    let mut sorted: Vec<&(String, Value)> = fields.iter().collect();
    sorted.sort_by(|a, b| a.0.as_bytes().cmp(b.0.as_bytes()));
    if let Some(pair) = sorted.windows(2).find(|w| w[0].0 == w[1].0) {
        return Err(EncodeError::DuplicateName(pair[0].0.clone()));
    }
    let count = u32::try_from(sorted.len()).map_err(|_| EncodeError::TooManyFields)?;
    let mut out = count.to_be_bytes().to_vec();
    for (name, value) in sorted {
        put_field(&mut out, name.as_bytes());
        put_field(&mut out, &encode_value(value));
    }
    Ok(out)
}

pub fn leaf_hash(record: &[u8]) -> Hash {
    sha256(&[LEAF_PREFIX, record])
}

pub fn node_hash(left: &Hash, right: &Hash) -> Hash {
    sha256(&[NODE_PREFIX, &left[..], &right[..]])
}

fn split_point(n: usize) -> usize {
    let mut k = 1;
    while k * 2 < n {
        k *= 2;
    }
    k
}

pub fn merkle_root(leaves: &[Hash]) -> Hash {
    match leaves.len() {
        0 => sha256(&[]),
        1 => leaves[0],
        n => {
            let k = split_point(n);
            node_hash(&merkle_root(&leaves[..k]), &merkle_root(&leaves[k..]))
        }
    }
}

pub fn audit_path(index: usize, leaves: &[Hash]) -> Option<Vec<Hash>> {
    let n = leaves.len();
    if index >= n {
        return None;
    }
    if n == 1 {
        return Some(Vec::new());
    }
    let k = split_point(n);
    if index < k {
        let mut path = audit_path(index, &leaves[..k])?;
        path.push(merkle_root(&leaves[k..]));
        Some(path)
    } else {
        let mut path = audit_path(index - k, &leaves[k..])?;
        path.push(merkle_root(&leaves[..k]));
        Some(path)
    }
}

pub fn verify_inclusion(leaf: &Hash, index: usize, size: usize, path: &[Hash], root: &Hash) -> bool {
    if index >= size {
        return false;
    }
    let mut fnode = index;
    let mut sn = size - 1;
    let mut r = *leaf;
    for p in path {
        if sn == 0 {
            return false;
        }
        if fnode & 1 == 1 || fnode == sn {
            r = node_hash(p, &r);
            if fnode & 1 == 0 {
                while fnode & 1 == 0 && fnode != 0 {
                    fnode >>= 1;
                    sn >>= 1;
                }
            }
        } else {
            r = node_hash(&r, p);
        }
        fnode >>= 1;
        sn >>= 1;
    }
    sn == 0 && &r == root
}

pub fn bundle_commitment(bundle_id: &str, leaves: &[Hash]) -> Hash {
    let root = merkle_root(leaves);
    let mut buf = BUNDLE_PREFIX.to_vec();
    buf.extend_from_slice(&VERSION.to_be_bytes());
    put_field(&mut buf, bundle_id.as_bytes());
    buf.extend_from_slice(&(leaves.len() as u64).to_be_bytes());
    buf.extend_from_slice(&root);
    sha256(&[&buf[..]])
}

pub fn to_hex(bytes: &[u8]) -> String {
    const DIGITS: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        s.push(DIGITS[(b >> 4) as usize] as char);
        s.push(DIGITS[(b & 0x0f) as usize] as char);
    }
    s
}

pub fn from_hex(s: &str) -> Option<Vec<u8>> {
    fn nibble(c: u8) -> Option<u8> {
        match c {
            b'0'..=b'9' => Some(c - b'0'),
            b'a'..=b'f' => Some(c - b'a' + 10),
            b'A'..=b'F' => Some(c - b'A' + 10),
            _ => None,
        }
    }
    let bytes = s.as_bytes();
    if bytes.len() % 2 != 0 {
        return None;
    }
    let mut out = Vec::with_capacity(bytes.len() / 2);
    for pair in bytes.chunks(2) {
        out.push((nibble(pair[0])? << 4) | nibble(pair[1])?);
    }
    Some(out)
}

pub fn hash_from_hex(s: &str) -> Option<Hash> {
    from_hex(s)?.try_into().ok()
}
