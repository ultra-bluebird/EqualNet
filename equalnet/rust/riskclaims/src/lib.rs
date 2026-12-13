//! Prototype of a "no claim without a risk estimate" pattern for knowledge agents,
//! plus an advisory-only entanglement detector whose output must pass through that pattern.
//!
//! This is a design proposal. The types make a claim without a risk vector
//! unrepresentable. They do not check that an estimate is honest or accurate.
//!
//! A draft cannot be placed in an answer:
//!
//! ```compile_fail
//! use riskclaims::{Answer, ClaimClass, Draft};
//! let draft = Draft::new("The tide table is posted.", ClaimClass::Evidence).unwrap();
//! let _ = Answer::new(vec![draft]);
//! ```
//!
//! A claim cannot be built by hand around the constructor:
//!
//! ```compile_fail
//! use riskclaims::{Claim, ClaimClass};
//! let _ = Claim { text: String::new(), class: ClaimClass::Evidence };
//! ```
//!
//! The intended flow:
//!
//! ```
//! use riskclaims::*;
//! let draft = Draft::new("The tide table is posted.", ClaimClass::Evidence).unwrap();
//! let risk = RiskVector::new(
//!     Estimate::bounded(0.0, 0.1).unwrap(),
//!     Estimate::bounded(0.0, 0.05).unwrap(),
//!     Estimate::unresolved(),
//!     Estimate::bounded(0.0, 0.1).unwrap(),
//! );
//! let answer = Answer::new(vec![draft.with_risk(risk)]).unwrap();
//! let policy = Policy::new(0.2).unwrap();
//! assert!(answer.render(&policy).contains("unresolved: privacy"));
//! ```

/// How a statement is labelled. Every claim carries one.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ClaimClass {
    Evidence,
    Assumption,
    SelfDescription,
    DesignProposal,
    ProjectPolicy,
    Law,
}

impl ClaimClass {
    pub fn label(self) -> &'static str {
        match self {
            ClaimClass::Evidence => "evidence",
            ClaimClass::Assumption => "assumption",
            ClaimClass::SelfDescription => "self-description",
            ClaimClass::DesignProposal => "design proposal",
            ClaimClass::ProjectPolicy => "project policy",
            ClaimClass::Law => "law",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RiskError {
    NotFinite,
    OutOfRange,
    InvertedInterval,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum InputError {
    EmptyText,
    NoClaims,
}

/// A risk estimate for one dimension. Lower values are better. Unresolved is explicit
/// and is never treated as acceptable.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Estimate {
    Unresolved,
    Bounded { low: f64, high: f64 },
}

impl Estimate {
    pub fn bounded(low: f64, high: f64) -> Result<Self, RiskError> {
        if !low.is_finite() || !high.is_finite() {
            return Err(RiskError::NotFinite);
        }
        if low < 0.0 || high > 1.0 {
            return Err(RiskError::OutOfRange);
        }
        if low > high {
            return Err(RiskError::InvertedInterval);
        }
        Ok(Estimate::Bounded { low, high })
    }

    pub fn unresolved() -> Self {
        Estimate::Unresolved
    }
}

/// One estimate per dimension. There is no Default, so no dimension can be skipped.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RiskVector {
    misleading: Estimate,
    harm: Estimate,
    privacy: Estimate,
    rights: Estimate,
}

impl RiskVector {
    pub fn new(misleading: Estimate, harm: Estimate, privacy: Estimate, rights: Estimate) -> Self {
        RiskVector { misleading, harm, privacy, rights }
    }

    fn dims(&self) -> [(&'static str, Estimate); 4] {
        [
            ("misleading", self.misleading),
            ("harm", self.harm),
            ("privacy", self.privacy),
            ("rights", self.rights),
        ]
    }
}

/// A statement with no risk estimate yet. It cannot be placed in an answer.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Draft {
    text: String,
    class: ClaimClass,
}

impl Draft {
    pub fn new(text: &str, class: ClaimClass) -> Result<Self, InputError> {
        if text.trim().is_empty() {
            return Err(InputError::EmptyText);
        }
        Ok(Draft { text: text.trim().to_string(), class })
    }

    /// The only way to obtain a Claim.
    pub fn with_risk(self, risk: RiskVector) -> Claim {
        Claim { text: self.text, class: self.class, risk }
    }
}

/// A statement that carries a risk vector. Fields are private.
#[derive(Debug, Clone, PartialEq)]
pub struct Claim {
    text: String,
    class: ClaimClass,
    risk: RiskVector,
}

impl Claim {
    pub fn text(&self) -> &str {
        &self.text
    }

    pub fn class(&self) -> ClaimClass {
        self.class
    }

    pub fn risk(&self) -> &RiskVector {
        &self.risk
    }
}

/// The judgment for one claim. Each dimension is judged on its own and never averaged.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Status {
    Within,
    Unresolved(Vec<&'static str>),
    Elevated(Vec<&'static str>),
}

/// A ceiling on the upper bound of every dimension.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Policy {
    max_high: f64,
}

impl Policy {
    pub fn new(max_high: f64) -> Result<Self, RiskError> {
        if !max_high.is_finite() {
            return Err(RiskError::NotFinite);
        }
        if !(0.0..=1.0).contains(&max_high) {
            return Err(RiskError::OutOfRange);
        }
        Ok(Policy { max_high })
    }

    pub fn judge(&self, risk: &RiskVector) -> Status {
        let mut elevated = Vec::new();
        let mut unresolved = Vec::new();
        for (name, estimate) in risk.dims() {
            match estimate {
                Estimate::Unresolved => unresolved.push(name),
                Estimate::Bounded { high, .. } => {
                    if high > self.max_high {
                        elevated.push(name);
                    }
                }
            }
        }
        if !elevated.is_empty() {
            Status::Elevated(elevated)
        } else if !unresolved.is_empty() {
            Status::Unresolved(unresolved)
        } else {
            Status::Within
        }
    }
}

/// An answer is built only from claims, and only an answer can be rendered.
#[derive(Debug, Clone, PartialEq)]
pub struct Answer {
    claims: Vec<Claim>,
}

impl Answer {
    pub fn new(claims: Vec<Claim>) -> Result<Self, InputError> {
        if claims.is_empty() {
            return Err(InputError::NoClaims);
        }
        Ok(Answer { claims })
    }

    /// Every claim is shown with its label and status. Nothing is silently dropped,
    /// so a high or unresolved estimate changes the label and not the assistance.
    pub fn render(&self, policy: &Policy) -> String {
        let mut out = String::new();
        for claim in &self.claims {
            let tag = match policy.judge(&claim.risk) {
                Status::Within => "within bound".to_string(),
                Status::Unresolved(dims) => format!("unresolved: {}", dims.join(", ")),
                Status::Elevated(dims) => format!("elevated: {}", dims.join(", ")),
            };
            out.push_str(&format!("[{}] {} ({})\n", claim.class.label(), claim.text, tag));
        }
        out
    }
}

/// Advisory-only drag-anomaly detector. A one-sided CUSUM on the fractional speed deficit
/// against a locally calibrated stride. It never states that an animal is entangled.
///
/// The commitment is the lowercase hexadecimal SHA-256 of the advisory JSON text. The key order
/// of that text is deterministic only while serde_json's `preserve_order` feature stays off.
pub mod entanglement_alert {
    use serde_json::json;
    use sha2::{Digest, Sha256};

    #[derive(Debug, PartialEq)]
    pub enum InputError {
        BadConfig,
        NonFinite,
        OutOfRange,
        TimeNotIncreasing,
    }

    #[derive(Clone, Copy, Debug)]
    pub struct Config {
        pub baseline_stride_m: f64, // metres per beat, calibrated locally
        pub slack_k: f64,           // dimensionless, 0..1
        pub threshold_h: f64,       // dimensionless, > 0
        pub min_effort_hz: f64,     // below this the animal is treated as resting
        pub max_gap_s: f64,         // statistic resets across longer gaps
    }

    #[derive(Clone, Copy, Debug)]
    pub struct Sample {
        pub t_s: f64,
        pub speed_ms: f64,
        pub effort_hz: f64,
    }

    #[derive(Debug)]
    pub struct Advisory {
        pub t_s: f64,
        pub score: f64,
        pub json: String,
        pub commitment_hex: String,
    }

    pub struct Detector {
        cfg: Config,
        s: f64,
        last_t: Option<f64>,
    }

    impl Detector {
        pub fn new(cfg: Config) -> Result<Self, InputError> {
            let ok = [cfg.baseline_stride_m, cfg.slack_k, cfg.threshold_h, cfg.min_effort_hz, cfg.max_gap_s]
                .iter()
                .all(|v| v.is_finite())
                && cfg.baseline_stride_m > 0.0
                && (0.0..1.0).contains(&cfg.slack_k)
                && cfg.threshold_h > 0.0
                && cfg.min_effort_hz >= 0.0
                && cfg.max_gap_s > 0.0;
            if !ok {
                return Err(InputError::BadConfig);
            }
            Ok(Self { cfg, s: 0.0, last_t: None })
        }

        pub fn update(&mut self, x: Sample) -> Result<Option<Advisory>, InputError> {
            if !(x.t_s.is_finite() && x.speed_ms.is_finite() && x.effort_hz.is_finite()) {
                return Err(InputError::NonFinite);
            }
            if !(0.0..=10.0).contains(&x.speed_ms) || !(0.0..=5.0).contains(&x.effort_hz) {
                return Err(InputError::OutOfRange);
            }
            if let Some(prev) = self.last_t {
                if x.t_s <= prev {
                    return Err(InputError::TimeNotIncreasing);
                }
                if x.t_s - prev > self.cfg.max_gap_s {
                    self.s = 0.0;
                }
            }
            self.last_t = Some(x.t_s);
            if x.effort_hz <= 0.0 || x.effort_hz < self.cfg.min_effort_hz {
                return Ok(None);
            }
            let expected = self.cfg.baseline_stride_m * x.effort_hz;
            let deficit = 1.0 - x.speed_ms / expected;
            self.s = (self.s + deficit - self.cfg.slack_k).max(0.0);
            if self.s <= self.cfg.threshold_h {
                return Ok(None);
            }
            let body = json!({
                "schema": "entanglement-advisory-v1",
                "t_s": x.t_s,
                "score": self.s,
                "class": "possible_drag_anomaly"
            });
            let text = serde_json::to_string(&body).map_err(|_| InputError::NonFinite)?;
            let digest = Sha256::digest(text.as_bytes());
            let adv = Advisory { t_s: x.t_s, score: self.s, json: text, commitment_hex: format!("{:x}", digest) };
            self.s = 0.0;
            Ok(Some(adv))
        }
    }
}

/// Turns an advisory into a draft claim, labelled as an assumption. The draft still has to
/// receive a risk vector through `Draft::with_risk` before it can appear in an answer.
pub fn advisory_draft(adv: &entanglement_alert::Advisory) -> Result<Draft, InputError> {
    let text = format!(
        "Possible drag anomaly with detector score {:.2} at t = {:.1} s; this is an advisory and not a confirmed entanglement",
        adv.score, adv.t_s
    );
    Draft::new(&text, ClaimClass::Assumption)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bounded(low: f64, high: f64) -> Estimate {
        Estimate::bounded(low, high).unwrap()
    }

    fn claim(text: &str, risk: RiskVector) -> Claim {
        Draft::new(text, ClaimClass::Evidence).unwrap().with_risk(risk)
    }

    fn low() -> RiskVector {
        RiskVector::new(bounded(0.0, 0.05), bounded(0.0, 0.05), bounded(0.0, 0.05), bounded(0.0, 0.05))
    }

    #[test]
    fn rejects_bad_estimates() {
        assert_eq!(Estimate::bounded(f64::NAN, 0.5), Err(RiskError::NotFinite));
        assert_eq!(Estimate::bounded(0.0, 1.5), Err(RiskError::OutOfRange));
        assert_eq!(Estimate::bounded(-0.1, 0.5), Err(RiskError::OutOfRange));
        assert_eq!(Estimate::bounded(0.6, 0.5), Err(RiskError::InvertedInterval));
    }

    #[test]
    fn rejects_empty_input() {
        assert_eq!(Draft::new("   ", ClaimClass::Evidence), Err(InputError::EmptyText));
        assert_eq!(Answer::new(Vec::new()), Err(InputError::NoClaims));
        assert_eq!(Policy::new(1.5), Err(RiskError::OutOfRange));
    }

    #[test]
    fn one_elevated_dimension_is_not_averaged_away() {
        let risk = RiskVector::new(bounded(0.0, 0.0), bounded(0.0, 0.9), bounded(0.0, 0.0), bounded(0.0, 0.0));
        let policy = Policy::new(0.2).unwrap();
        assert_eq!(policy.judge(&risk), Status::Elevated(vec!["harm"]));
    }

    #[test]
    fn unresolved_is_never_within() {
        let risk = RiskVector::new(bounded(0.0, 0.0), bounded(0.0, 0.0), Estimate::unresolved(), bounded(0.0, 0.0));
        let policy = Policy::new(0.2).unwrap();
        assert_eq!(policy.judge(&risk), Status::Unresolved(vec!["privacy"]));
    }

    #[test]
    fn elevated_takes_precedence_over_unresolved() {
        let risk = RiskVector::new(Estimate::unresolved(), bounded(0.0, 0.9), bounded(0.0, 0.0), bounded(0.0, 0.0));
        let policy = Policy::new(0.2).unwrap();
        assert_eq!(policy.judge(&risk), Status::Elevated(vec!["harm"]));
    }

    #[test]
    fn render_keeps_every_claim() {
        let risky = RiskVector::new(bounded(0.0, 0.9), Estimate::unresolved(), bounded(0.0, 0.0), bounded(0.0, 0.0));
        let answer = Answer::new(vec![claim("one", low()), claim("two", risky), claim("three", low())]).unwrap();
        let text = answer.render(&Policy::new(0.2).unwrap());
        assert_eq!(text.lines().count(), 3);
        assert!(text.contains("[evidence] two (elevated: misleading)"));
    }
}

#[cfg(test)]
mod alert_tests {
    use super::entanglement_alert::{Advisory, Config, Detector, InputError as AlertError, Sample};
    use super::{advisory_draft, Answer, Estimate, Policy, RiskVector};
    use sha2::{Digest, Sha256};

    fn cfg() -> Config {
        Config { baseline_stride_m: 0.5, slack_k: 0.1, threshold_h: 1.0, min_effort_hz: 0.5, max_gap_s: 5.0 }
    }

    fn sample(t_s: f64, speed_ms: f64, effort_hz: f64) -> Sample {
        Sample { t_s, speed_ms, effort_hz }
    }

    fn fire() -> Advisory {
        let mut d = Detector::new(cfg()).unwrap();
        let mut last = None;
        for i in 1..=4 {
            last = d.update(sample(i as f64, 0.3, 1.0)).unwrap();
        }
        last.expect("an advisory on the fourth sample")
    }

    #[test]
    fn bad_configs_are_rejected() {
        let mut c = cfg();
        c.slack_k = 1.0;
        assert_eq!(Detector::new(c).err(), Some(AlertError::BadConfig));
        let mut c = cfg();
        c.threshold_h = 0.0;
        assert_eq!(Detector::new(c).err(), Some(AlertError::BadConfig));
        let mut c = cfg();
        c.baseline_stride_m = f64::NAN;
        assert_eq!(Detector::new(c).err(), Some(AlertError::BadConfig));
        let mut c = cfg();
        c.max_gap_s = 0.0;
        assert_eq!(Detector::new(c).err(), Some(AlertError::BadConfig));
        let mut c = cfg();
        c.min_effort_hz = -0.1;
        assert_eq!(Detector::new(c).err(), Some(AlertError::BadConfig));
    }

    #[test]
    fn bad_samples_are_rejected_without_changing_state() {
        let mut d = Detector::new(cfg()).unwrap();
        assert!(matches!(d.update(sample(f64::NAN, 0.5, 1.0)), Err(AlertError::NonFinite)));
        assert!(matches!(d.update(sample(1.0, 11.0, 1.0)), Err(AlertError::OutOfRange)));
        assert!(matches!(d.update(sample(1.0, 0.5, 6.0)), Err(AlertError::OutOfRange)));
        assert!(d.update(sample(2.0, 0.5, 1.0)).is_ok());
        assert!(matches!(d.update(sample(2.0, 0.5, 1.0)), Err(AlertError::TimeNotIncreasing)));
    }

    #[test]
    fn steady_swimming_stays_quiet() {
        let mut d = Detector::new(cfg()).unwrap();
        for i in 1..=50 {
            assert!(d.update(sample(i as f64, 0.5, 1.0)).unwrap().is_none());
        }
    }

    #[test]
    fn a_sustained_deficit_fires_once_and_resets() {
        let mut d = Detector::new(cfg()).unwrap();
        let mut fired = Vec::new();
        for i in 1..=5 {
            fired.push(d.update(sample(i as f64, 0.3, 1.0)).unwrap().is_some());
        }
        assert_eq!(fired, vec![false, false, false, true, false]);
    }

    #[test]
    fn a_long_gap_resets_the_statistic() {
        let mut d = Detector::new(cfg()).unwrap();
        for i in 1..=3 {
            assert!(d.update(sample(i as f64, 0.3, 1.0)).unwrap().is_none());
        }
        assert!(d.update(sample(20.0, 0.3, 1.0)).unwrap().is_none());
        assert!(d.update(sample(21.0, 0.3, 1.0)).unwrap().is_none());
        assert!(d.update(sample(22.0, 0.3, 1.0)).unwrap().is_none());
        assert!(d.update(sample(23.0, 0.3, 1.0)).unwrap().is_some());
    }

    #[test]
    fn resting_samples_are_ignored_and_do_not_clear_the_statistic() {
        let mut d = Detector::new(cfg()).unwrap();
        for i in 1..=3 {
            assert!(d.update(sample(i as f64, 0.3, 1.0)).unwrap().is_none());
        }
        assert!(d.update(sample(4.0, 0.1, 0.2)).unwrap().is_none());
        assert!(d.update(sample(5.0, 0.3, 1.0)).unwrap().is_some());
    }

    #[test]
    fn zero_effort_never_divides_by_zero() {
        let mut c = cfg();
        c.min_effort_hz = 0.0;
        let mut d = Detector::new(c).unwrap();
        assert!(d.update(sample(1.0, 0.0, 0.0)).unwrap().is_none());
        assert!(d.update(sample(2.0, 0.0, 0.0)).unwrap().is_none());
    }

    #[test]
    fn the_advisory_is_labelled_and_committed() {
        let adv = fire();
        let value: serde_json::Value = serde_json::from_str(&adv.json).unwrap();
        assert_eq!(value["schema"], "entanglement-advisory-v1");
        assert_eq!(value["class"], "possible_drag_anomaly");
        assert_eq!(adv.commitment_hex.len(), 64);
        assert_eq!(adv.commitment_hex, format!("{:x}", Sha256::digest(adv.json.as_bytes())));
    }

    #[test]
    fn an_advisory_reaches_an_answer_only_through_a_risk_vector() {
        let adv = fire();
        let draft = advisory_draft(&adv).unwrap();
        let risk = RiskVector::new(
            Estimate::bounded(0.0, 0.3).unwrap(),
            Estimate::unresolved(),
            Estimate::bounded(0.0, 0.05).unwrap(),
            Estimate::bounded(0.0, 0.05).unwrap(),
        );
        let answer = Answer::new(vec![draft.with_risk(risk)]).unwrap();
        let text = answer.render(&Policy::new(0.2).unwrap());
        assert!(text.starts_with("[assumption] Possible drag anomaly"));
        assert!(text.contains("elevated: misleading"));
    }
}
