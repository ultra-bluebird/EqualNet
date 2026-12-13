//! Append-only commitment log built on a plain SHA-256 hash chain.
//!
//! Design proposal. The chain makes edits, reordering and splicing detectable by anyone who
//! holds an earlier checkpoint. On its own it does not authenticate the writer, prove that the
//! log was not truncated, or show that two readers saw the same log.
//!
//! Each entry hash is SHA-256 over: a fixed domain string, a zero byte, the entry index as eight
//! big-endian bytes, the previous hash, the payload length as eight big-endian bytes, and the payload.

use sha2::{Digest, Sha256};

const DOMAIN: &[u8] = b"equalnet.commit.v1";

/// Largest payload accepted for one entry, in bytes.
pub const MAX_PAYLOAD: usize = 1 << 20;

/// The previous hash of the first entry, and the head of an empty log.
pub const GENESIS: [u8; 32] = [0u8; 32];

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum LogError {
    PayloadTooLarge,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum VerifyError {
    BadIndex(u64),
    BrokenLink(u64),
    BadHash(u64),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CheckpointError {
    Unverifiable(VerifyError),
    Truncated { have: u64, expected: u64 },
    Diverged,
}

fn entry_hash(index: u64, prev: &[u8; 32], payload: &[u8]) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(DOMAIN);
    hasher.update([0u8]);
    hasher.update(index.to_be_bytes());
    hasher.update(prev);
    hasher.update((payload.len() as u64).to_be_bytes());
    hasher.update(payload);
    let out = hasher.finalize();
    let mut bytes = [0u8; 32];
    bytes.copy_from_slice(&out);
    bytes
}

/// Lowercase hexadecimal text for a byte string.
pub fn to_hex(bytes: &[u8]) -> String {
    const DIGITS: &[u8; 16] = b"0123456789abcdef";
    let mut text = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        text.push(DIGITS[(b >> 4) as usize] as char);
        text.push(DIGITS[(b & 0x0f) as usize] as char);
    }
    text
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Entry {
    index: u64,
    prev: [u8; 32],
    hash: [u8; 32],
    payload: Vec<u8>,
}

impl Entry {
    pub fn index(&self) -> u64 {
        self.index
    }

    pub fn prev(&self) -> &[u8; 32] {
        &self.prev
    }

    pub fn hash(&self) -> &[u8; 32] {
        &self.hash
    }

    pub fn payload(&self) -> &[u8] {
        &self.payload
    }
}

/// A size and head hash that a reader keeps outside the log.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Checkpoint {
    pub size: u64,
    pub head: [u8; 32],
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Log {
    entries: Vec<Entry>,
}

impl Log {
    pub fn new() -> Self {
        Log { entries: Vec::new() }
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub fn head(&self) -> [u8; 32] {
        match self.entries.last() {
            Some(entry) => entry.hash,
            None => GENESIS,
        }
    }

    pub fn append(&mut self, payload: &[u8]) -> Result<&Entry, LogError> {
        if payload.len() > MAX_PAYLOAD {
            return Err(LogError::PayloadTooLarge);
        }
        let index = self.entries.len() as u64;
        let prev = self.head();
        let hash = entry_hash(index, &prev, payload);
        self.entries.push(Entry { index, prev, hash, payload: payload.to_vec() });
        Ok(&self.entries[self.entries.len() - 1])
    }

    pub fn checkpoint(&self) -> Checkpoint {
        Checkpoint { size: self.entries.len() as u64, head: self.head() }
    }

    /// A checkpoint for an earlier size, or None when the log is shorter than that.
    pub fn checkpoint_at(&self, size: u64) -> Option<Checkpoint> {
        if size > self.entries.len() as u64 {
            return None;
        }
        let head = if size == 0 { GENESIS } else { self.entries[(size - 1) as usize].hash };
        Some(Checkpoint { size, head })
    }

    /// Recomputes every link. A pass shows internal consistency only.
    pub fn verify(&self) -> Result<(), VerifyError> {
        let mut prev = GENESIS;
        for (i, entry) in self.entries.iter().enumerate() {
            let expected = i as u64;
            if entry.index != expected {
                return Err(VerifyError::BadIndex(expected));
            }
            if entry.prev != prev {
                return Err(VerifyError::BrokenLink(expected));
            }
            if entry_hash(entry.index, &entry.prev, &entry.payload) != entry.hash {
                return Err(VerifyError::BadHash(expected));
            }
            prev = entry.hash;
        }
        Ok(())
    }

    /// Checks that this log still contains the history a reader remembered.
    pub fn check_checkpoint(&self, cp: &Checkpoint) -> Result<(), CheckpointError> {
        self.verify().map_err(CheckpointError::Unverifiable)?;
        let have = self.entries.len() as u64;
        if cp.size > have {
            return Err(CheckpointError::Truncated { have, expected: cp.size });
        }
        let head = if cp.size == 0 { GENESIS } else { self.entries[(cp.size - 1) as usize].hash };
        if head != cp.head {
            return Err(CheckpointError::Diverged);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn three() -> Log {
        let mut log = Log::new();
        for payload in [&b"first"[..], &b"second"[..], &b"third"[..]] {
            log.append(payload).unwrap();
        }
        log
    }

    fn rewrite(log: &mut Log) {
        let mut prev = GENESIS;
        for (i, entry) in log.entries.iter_mut().enumerate() {
            entry.index = i as u64;
            entry.prev = prev;
            entry.hash = entry_hash(entry.index, &prev, &entry.payload);
            prev = entry.hash;
        }
    }

    #[test]
    fn known_answer_from_an_independent_implementation() {
        let log = three();
        assert_eq!(to_hex(log.entries[0].hash()), "8d81361c17408c71cba507c9c4a958d554723bc189885954044cd3ec99424c14");
        assert_eq!(to_hex(log.entries[1].hash()), "ac07a8abf6315d28466b940ba4ab6f2c2712ccbc166ea2f888f955e227071d83");
        assert_eq!(to_hex(&log.head()).len(), 64);
    }

    #[test]
    fn a_clean_log_verifies() {
        assert_eq!(three().verify(), Ok(()));
        assert_eq!(Log::new().verify(), Ok(()));
        assert_eq!(Log::new().head(), GENESIS);
    }

    #[test]
    fn an_in_place_edit_is_detected() {
        let mut log = three();
        log.entries[1].payload = b"edited".to_vec();
        assert_eq!(log.verify(), Err(VerifyError::BadHash(1)));
    }

    #[test]
    fn reordering_is_detected() {
        let mut log = three();
        log.entries.swap(0, 1);
        assert_eq!(log.verify(), Err(VerifyError::BadIndex(0)));
    }

    #[test]
    fn a_writer_can_recompute_the_whole_chain_and_only_a_checkpoint_catches_it() {
        let mut log = three();
        let cp = log.checkpoint();
        log.entries[1].payload = b"edited".to_vec();
        rewrite(&mut log);
        assert_eq!(log.verify(), Ok(()));
        assert_eq!(log.check_checkpoint(&cp), Err(CheckpointError::Diverged));
    }

    #[test]
    fn truncation_passes_verification_and_only_a_checkpoint_catches_it() {
        let mut log = three();
        let cp = log.checkpoint();
        log.entries.truncate(2);
        assert_eq!(log.verify(), Ok(()));
        assert_eq!(log.check_checkpoint(&cp), Err(CheckpointError::Truncated { have: 2, expected: 3 }));
    }

    #[test]
    fn two_different_continuations_both_verify_so_a_fork_needs_comparison_between_readers() {
        let base = three();
        let cp = base.checkpoint();
        let mut left = base.clone();
        let mut right = base.clone();
        left.append(b"shown to one reader").unwrap();
        right.append(b"shown to another reader").unwrap();
        assert_eq!(left.verify(), Ok(()));
        assert_eq!(right.verify(), Ok(()));
        assert_eq!(left.check_checkpoint(&cp), Ok(()));
        assert_eq!(right.check_checkpoint(&cp), Ok(()));
        assert_ne!(left.head(), right.head());
    }

    #[test]
    fn earlier_checkpoints_stay_valid_as_the_log_grows() {
        let mut log = three();
        let cp = log.checkpoint_at(2).unwrap();
        log.append(b"fourth").unwrap();
        assert_eq!(log.check_checkpoint(&cp), Ok(()));
        assert_eq!(log.checkpoint_at(9), None);
    }

    #[test]
    fn oversized_payloads_are_rejected_without_changing_the_log() {
        let mut log = three();
        let before = log.head();
        assert_eq!(log.append(&vec![0u8; MAX_PAYLOAD + 1]).err(), Some(LogError::PayloadTooLarge));
        assert_eq!(log.head(), before);
        assert_eq!(log.len(), 3);
    }
}
