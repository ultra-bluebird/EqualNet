// SPDX-License-Identifier: MIT OR Apache-2.0
//! Classify differences between an old loader and a verified-load loader.
//! Allowed: Equivalent, Stricter. Violations: Looser, DifferentValue.

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Outcome {
    Ok(Vec<u8>),
    Refuse(String),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Class {
    Equivalent,
    Stricter,
    Looser,
    DifferentValue,
}

impl Class {
    pub fn is_violation(self) -> bool {
        matches!(self, Class::Looser | Class::DifferentValue)
    }
}

pub fn classify(old: &Outcome, new: &Outcome) -> Class {
    match (old, new) {
        (Outcome::Ok(a), Outcome::Ok(b)) => {
            if a == b { Class::Equivalent } else { Class::DifferentValue }
        }
        (Outcome::Refuse(_), Outcome::Refuse(_)) => Class::Equivalent,
        (Outcome::Ok(_), Outcome::Refuse(_)) => Class::Stricter,
        (Outcome::Refuse(_), Outcome::Ok(_)) => Class::Looser,
    }
}

/// Deterministic xorshift64* generator; seed must be non-zero.
pub struct XorShift(u64);

impl XorShift {
    pub fn new(seed: u64) -> Option<Self> {
        if seed == 0 { None } else { Some(Self(seed)) }
    }
    pub fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.0 = x;
        x.wrapping_mul(0x2545F4914F6CDD1D)
    }
}

pub fn mutate(data: &[u8], rng: &mut XorShift) -> Vec<u8> {
    let mut v = data.to_vec();
    match rng.next_u64() % 3 {
        0 if !v.is_empty() => {
            let i = (rng.next_u64() as usize) % v.len();
            v[i] ^= 1 << (rng.next_u64() % 8);
        }
        1 if !v.is_empty() => {
            let i = (rng.next_u64() as usize) % v.len();
            v.truncate(i);
        }
        _ => v.push((rng.next_u64() & 0xff) as u8),
    }
    v
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Stand-in only: FNV-1a 64. Not cryptographic and not cc256.
    fn stand_in(bytes: &[u8]) -> u64 {
        let mut h: u64 = 0xcbf29ce484222325;
        for b in bytes {
            h ^= u64::from(*b);
            h = h.wrapping_mul(0x100000001b3);
        }
        h
    }

    fn pack(payload: &[u8]) -> Vec<u8> {
        let mut v = stand_in(payload).to_be_bytes().to_vec();
        v.extend_from_slice(payload);
        v
    }

    fn old_loader(d: &[u8]) -> Outcome {
        if d.len() < 8 { Outcome::Refuse("format".into()) } else { Outcome::Ok(d[8..].to_vec()) }
    }

    fn new_loader(d: &[u8]) -> Outcome {
        if d.len() < 8 {
            return Outcome::Refuse("format".into());
        }
        let (dig, body) = d.split_at(8);
        if dig == stand_in(body).to_be_bytes() {
            Outcome::Ok(body.to_vec())
        } else {
            Outcome::Refuse("digest".into())
        }
    }

    #[test]
    fn valid_equivalent_and_mutations_never_violate() {
        let mut rng = XorShift::new(0x9E3779B97F4A7C15).unwrap();
        let valid = [pack(b"alpha"), pack(b"beta-beta"), pack(b"")];
        let mut stricter = 0;
        for v in &valid {
            assert_eq!(classify(&old_loader(v), &new_loader(v)), Class::Equivalent);
            for _ in 0..500 {
                let m = mutate(v, &mut rng);
                let c = classify(&old_loader(&m), &new_loader(&m));
                assert!(!c.is_violation());
                if c == Class::Stricter {
                    stricter += 1;
                }
            }
        }
        assert!(stricter > 0);
    }

    #[test]
    fn looser_is_detected_and_zero_seed_rejected() {
        let old = Outcome::Refuse("x".into());
        let new = Outcome::Ok(vec![1]);
        assert!(classify(&old, &new).is_violation());
        assert!(XorShift::new(0).is_none());
    }
}
