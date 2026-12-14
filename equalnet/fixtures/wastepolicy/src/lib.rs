//! Reference model of a municipal waste routing policy with a consent guard.
//!
//! This is written from the supplied description and is not the Hercules code, which was not inspected. It has not been compiled,
//! tested or verified: no Rust toolchain, Kani or proptest was available when it was written.
//! A host's implant in use goes on hold unless the host has shown consent. The `Consent` type has no variant that lets a delegate's
//! input count as consent, so a delegate's input cannot release an item.
#![forbid(unsafe_code)]

pub const COMPOST_KG: f64 = 0.10;
pub const HAZARDOUS: f64 = 0.70;
pub const BIOMEDICAL: f64 = 0.80;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Category {
    Biodegradable,
    Other,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Route {
    Hold,
    Biomedical,
    Hazardous,
    Compost,
    Landfill,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Consent {
    NotAsked,
    Requested,
    GrantedBySelf,
    GrantedBySelfAssisted,
    Declined,
    Withdrawn,
    Paused,
    CannotBeAsked,
    DelegatedInput,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Refusal {
    BadMass,
    BadScore,
}

fn consent_shown(c: Consent) -> bool {
    matches!(c, Consent::GrantedBySelf | Consent::GrantedBySelfAssisted)
}

fn score_ok(x: f64) -> bool {
    x.is_finite() && (0.0..=1.0).contains(&x)
}

pub fn route(
    category: Category,
    mass_kg: f64,
    hazard: f64,
    biomedical: f64,
    implant_in_use: bool,
    consent: Consent,
) -> Result<Route, Refusal> {
    if !(mass_kg.is_finite() && mass_kg >= 0.0) {
        return Err(Refusal::BadMass);
    }
    if !score_ok(hazard) || !score_ok(biomedical) {
        return Err(Refusal::BadScore);
    }
    if implant_in_use && !consent_shown(consent) {
        return Ok(Route::Hold);
    }
    if biomedical >= BIOMEDICAL {
        return Ok(Route::Biomedical);
    }
    if hazard >= HAZARDOUS {
        return Ok(Route::Hazardous);
    }
    if category == Category::Biodegradable && mass_kg >= COMPOST_KG {
        return Ok(Route::Compost);
    }
    Ok(Route::Landfill)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn below(x: f64) -> f64 {
        f64::from_bits(x.to_bits() - 1)
    }

    const NOT_SELF: [Consent; 7] = [
        Consent::NotAsked,
        Consent::Requested,
        Consent::Declined,
        Consent::Withdrawn,
        Consent::Paused,
        Consent::CannotBeAsked,
        Consent::DelegatedInput,
    ];

    #[test]
    fn thresholds_are_inclusive() {
        let c = Consent::NotAsked;
        assert_eq!(route(Category::Other, 0.0, 0.0, BIOMEDICAL, false, c), Ok(Route::Biomedical));
        assert_eq!(route(Category::Other, 0.0, 0.0, below(BIOMEDICAL), false, c), Ok(Route::Landfill));
        assert_eq!(route(Category::Other, 0.0, HAZARDOUS, 0.0, false, c), Ok(Route::Hazardous));
        assert_eq!(route(Category::Other, 0.0, below(HAZARDOUS), 0.0, false, c), Ok(Route::Landfill));
        assert_eq!(route(Category::Biodegradable, COMPOST_KG, 0.0, 0.0, false, c), Ok(Route::Compost));
        assert_eq!(route(Category::Biodegradable, below(COMPOST_KG), 0.0, 0.0, false, c), Ok(Route::Landfill));
    }

    #[test]
    fn compost_never_takes_a_hazardous_or_biomedical_item() {
        for i in 0..=100 {
            for j in 0..=100 {
                let (h, b) = (i as f64 / 100.0, j as f64 / 100.0);
                let r = route(Category::Biodegradable, 5.0, h, b, false, Consent::NotAsked);
                if h >= HAZARDOUS || b >= BIOMEDICAL {
                    assert_ne!(r, Ok(Route::Compost));
                }
            }
        }
    }

    #[test]
    fn implant_in_use_is_held_until_self_consent() {
        for c in NOT_SELF {
            assert_eq!(route(Category::Other, 1.0, 0.0, 0.0, true, c), Ok(Route::Hold));
        }
        for c in [Consent::GrantedBySelf, Consent::GrantedBySelfAssisted] {
            assert_eq!(route(Category::Other, 1.0, 0.0, 0.0, true, c), Ok(Route::Landfill));
        }
        assert_eq!(route(Category::Other, 1.0, 0.0, 0.0, false, Consent::NotAsked), Ok(Route::Landfill));
    }

    #[test]
    fn bad_inputs_are_refused() {
        let c = Consent::NotAsked;
        assert_eq!(route(Category::Other, f64::NAN, 0.0, 0.0, false, c), Err(Refusal::BadMass));
        assert_eq!(route(Category::Other, -0.1, 0.0, 0.0, false, c), Err(Refusal::BadMass));
        assert_eq!(route(Category::Other, 1.0, 1.01, 0.0, false, c), Err(Refusal::BadScore));
        assert_eq!(route(Category::Other, 1.0, 0.0, f64::NAN, false, c), Err(Refusal::BadScore));
    }
}

#[cfg(kani)]
mod proofs {
    use super::*;

    #[kani::proof]
    #[kani::unwind(10)]
    fn implant_without_self_consent_is_held() {
        let mass: f64 = kani::any();
        let h: f64 = kani::any();
        let b: f64 = kani::any();
        kani::assume(mass.is_finite() && mass >= 0.0);
        kani::assume(h.is_finite() && (0.0..=1.0).contains(&h));
        kani::assume(b.is_finite() && (0.0..=1.0).contains(&b));
        let states = [
            Consent::NotAsked,
            Consent::Requested,
            Consent::Declined,
            Consent::Withdrawn,
            Consent::Paused,
            Consent::CannotBeAsked,
            Consent::DelegatedInput,
        ];
        for c in states {
            assert_eq!(route(Category::Other, mass, h, b, true, c), Ok(Route::Hold));
        }
    }

    #[kani::proof]
    fn compost_excludes_hazardous_and_biomedical() {
        let mass: f64 = kani::any();
        let h: f64 = kani::any();
        let b: f64 = kani::any();
        kani::assume(mass.is_finite() && mass >= 0.0);
        kani::assume(h.is_finite() && (0.0..=1.0).contains(&h));
        kani::assume(b.is_finite() && (0.0..=1.0).contains(&b));
        kani::assume(h >= HAZARDOUS || b >= BIOMEDICAL);
        assert_ne!(route(Category::Biodegradable, mass, h, b, false, Consent::NotAsked), Ok(Route::Compost));
    }
}
