//! Prototype of a "no claim without a risk estimate" pattern for knowledge agents.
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
