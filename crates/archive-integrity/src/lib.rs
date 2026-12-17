// SPDX-License-Identifier: MIT OR Apache-2.0
//! Backup manifest verification, 3-2-1 check and loss probability.
//!
//! Hashing is injected through [`Cc256Hasher`]; implement it with the project's
//! cc256 function. Not SHA-256. Digests only; contents are never stored.
//! Symlinks are skipped, never followed. Whole files are read into memory, so
//! `max_file_bytes` must be supplied by the caller.

use std::collections::{BTreeMap, HashSet};
use std::fmt;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

pub trait Cc256Hasher {
    fn digest(&self, bytes: &[u8]) -> String;
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Entry {
    pub bytes: u64,
    pub digest: String,
}

pub type Manifest = BTreeMap<String, Entry>;

#[derive(Debug)]
pub enum IntegrityError {
    Io(io::Error),
    InvalidArgument(&'static str),
    FileTooLarge(String),
    NonUtf8Path,
}

impl fmt::Display for IntegrityError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "io error: {e}"),
            Self::InvalidArgument(m) => write!(f, "invalid argument: {m}"),
            Self::FileTooLarge(p) => write!(f, "file exceeds max_file_bytes: {p}"),
            Self::NonUtf8Path => write!(f, "non-UTF-8 path"),
        }
    }
}

impl std::error::Error for IntegrityError {}

impl From<io::Error> for IntegrityError {
    fn from(e: io::Error) -> Self {
        Self::Io(e)
    }
}

pub fn build_manifest<H: Cc256Hasher>(
    root: &Path,
    hasher: &H,
    max_file_bytes: u64,
) -> Result<(Manifest, usize), IntegrityError> {
    if max_file_bytes == 0 {
        return Err(IntegrityError::InvalidArgument("max_file_bytes must be positive"));
    }
    if !fs::metadata(root)?.is_dir() {
        return Err(IntegrityError::InvalidArgument("root is not a directory"));
    }
    let mut manifest = Manifest::new();
    let mut skipped = 0usize;
    let mut stack: Vec<PathBuf> = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        for item in fs::read_dir(&dir)? {
            let path = item?.path();
            let md = fs::symlink_metadata(&path)?;
            if md.file_type().is_symlink() {
                skipped += 1;
            } else if md.is_dir() {
                stack.push(path);
            } else if md.is_file() {
                if md.len() > max_file_bytes {
                    return Err(IntegrityError::FileTooLarge(
                        path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default(),
                    ));
                }
                let rel = path
                    .strip_prefix(root)
                    .map_err(|_| IntegrityError::InvalidArgument("path outside root"))?;
                let parts: Option<Vec<&str>> =
                    rel.components().map(|c| c.as_os_str().to_str()).collect();
                let key = parts.ok_or(IntegrityError::NonUtf8Path)?.join("/");
                let data = fs::read(&path)?;
                manifest.insert(key, Entry { bytes: md.len(), digest: hasher.digest(&data) });
            } else {
                skipped += 1;
            }
        }
    }
    Ok((manifest, skipped))
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Comparison {
    pub missing: Vec<String>,
    pub extra: Vec<String>,
    pub mismatched: Vec<String>,
}

impl Comparison {
    pub fn identical(&self) -> bool {
        self.missing.is_empty() && self.extra.is_empty() && self.mismatched.is_empty()
    }
}

pub fn compare_manifests(reference: &Manifest, other: &Manifest) -> Comparison {
    let mut c = Comparison::default();
    for (k, v) in reference {
        match other.get(k) {
            None => c.missing.push(k.clone()),
            Some(o) if o != v => c.mismatched.push(k.clone()),
            Some(_) => {}
        }
    }
    for k in other.keys() {
        if !reference.contains_key(k) {
            c.extra.push(k.clone());
        }
    }
    c
}

#[derive(Debug, Clone)]
pub struct CopyInfo {
    pub name: String,
    pub medium: String,
    pub offline_or_immutable: bool,
}

#[derive(Debug, PartialEq, Eq)]
pub struct ThreeTwoOne {
    pub three_copies: bool,
    pub two_media: bool,
    pub one_offline_or_immutable: bool,
}

impl ThreeTwoOne {
    pub fn all(&self) -> bool {
        self.three_copies && self.two_media && self.one_offline_or_immutable
    }
}

pub fn check_three_two_one(copies: &[CopyInfo]) -> Result<ThreeTwoOne, IntegrityError> {
    let names: HashSet<&str> = copies.iter().map(|c| c.name.as_str()).collect();
    if names.len() != copies.len() {
        return Err(IntegrityError::InvalidArgument("duplicate copy names"));
    }
    let media: HashSet<&str> = copies.iter().map(|c| c.medium.as_str()).collect();
    Ok(ThreeTwoOne {
        three_copies: copies.len() >= 3,
        two_media: media.len() >= 2,
        one_offline_or_immutable: copies.iter().any(|c| c.offline_or_immutable),
    })
}

/// P_loss = (1 - exp(-lambda * T))^c, independent copies, repair after detection.
pub fn loss_probability(
    lambda_per_copy_year: f64,
    scrub_interval_years: f64,
    copies: u16,
) -> Result<f64, IntegrityError> {
    if !lambda_per_copy_year.is_finite() || lambda_per_copy_year < 0.0 {
        return Err(IntegrityError::InvalidArgument("lambda must be finite and >= 0"));
    }
    if !scrub_interval_years.is_finite() || scrub_interval_years <= 0.0 || copies == 0 {
        return Err(IntegrityError::InvalidArgument("invalid interval or copy count"));
    }
    let p = 1.0 - (-lambda_per_copy_year * scrub_interval_years).exp();
    Ok(p.powi(i32::from(copies)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU32, Ordering};

    /// Stand-in only: FNV-1a 64. Not cryptographic and not cc256.
    struct StandIn;
    impl Cc256Hasher for StandIn {
        fn digest(&self, bytes: &[u8]) -> String {
            let mut h: u64 = 0xcbf29ce484222325;
            for b in bytes {
                h ^= u64::from(*b);
                h = h.wrapping_mul(0x100000001b3);
            }
            format!("{h:016x}")
        }
    }

    static N: AtomicU32 = AtomicU32::new(0);

    fn tmp() -> PathBuf {
        let d = std::env::temp_dir().join(format!(
            "archive-integrity-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
        fs::create_dir_all(&d).unwrap();
        d
    }

    fn put(root: &Path, rel: &str, data: &[u8]) {
        let p = root.join(rel);
        fs::create_dir_all(p.parent().unwrap()).unwrap();
        fs::write(p, data).unwrap();
    }

    #[test]
    fn detects_corruption_missing_extra() {
        let (a, b) = (tmp(), tmp());
        put(&a, "a", b"1");
        put(&a, "b", b"2");
        put(&b, "a", b"X");
        put(&b, "c", b"3");
        let (ra, _) = build_manifest(&a, &StandIn, 1024).unwrap();
        let (rb, _) = build_manifest(&b, &StandIn, 1024).unwrap();
        let c = compare_manifests(&ra, &rb);
        assert_eq!(c.mismatched, vec!["a"]);
        assert_eq!(c.missing, vec!["b"]);
        assert_eq!(c.extra, vec!["c"]);
        let _ = (fs::remove_dir_all(a), fs::remove_dir_all(b));
    }

    #[test]
    fn size_cap_and_zero_cap_rejected() {
        let a = tmp();
        put(&a, "f", &[0u8; 10]);
        assert!(matches!(build_manifest(&a, &StandIn, 5), Err(IntegrityError::FileTooLarge(_))));
        assert!(matches!(build_manifest(&a, &StandIn, 0), Err(IntegrityError::InvalidArgument(_))));
        let _ = fs::remove_dir_all(a);
    }

    #[cfg(unix)]
    #[test]
    fn symlinks_are_skipped() {
        let a = tmp();
        put(&a, "a", b"1");
        std::os::unix::fs::symlink(a.join("a"), a.join("link")).unwrap();
        let (m, skipped) = build_manifest(&a, &StandIn, 1024).unwrap();
        assert_eq!(m.len(), 1);
        assert_eq!(skipped, 1);
        let _ = fs::remove_dir_all(a);
    }

    #[test]
    fn three_two_one_logic() {
        let c = |n: &str, m: &str, o: bool| CopyInfo {
            name: n.into(),
            medium: m.into(),
            offline_or_immutable: o,
        };
        assert!(check_three_two_one(&[c("a", "ssd", false), c("b", "hdd", false), c("c", "tape", true)])
            .unwrap()
            .all());
        assert!(!check_three_two_one(&[c("a", "ssd", false)]).unwrap().all());
        assert!(check_three_two_one(&[c("a", "x", true), c("a", "y", true)]).is_err());
    }

    #[test]
    fn more_copies_lower_loss_and_validation() {
        let p2 = loss_probability(0.05, 0.5, 2).unwrap();
        let p3 = loss_probability(0.05, 0.5, 3).unwrap();
        assert!(p3 < p2);
        assert!(loss_probability(f64::NAN, 0.5, 2).is_err());
        assert!(loss_probability(0.05, 0.0, 2).is_err());
        assert!(loss_probability(0.05, 0.5, 0).is_err());
    }
}
