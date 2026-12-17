// SPDX-License-Identifier: MIT OR Apache-2.0
//! Rust binding of the consent / authority / provenance policy.
//! Classification only: ALLOW_CLASSIFICATION_ONLY is never authorization.

const ALWAYS: [&str; 6] = ["stop", "pause", "isolate", "recover", "exit", "veto"];
pub const MAX_ACTION_CHARS: usize = 100; // fixture; authoritative field: policy-fidelity.aln

#[derive(Debug, Clone, PartialEq)]
pub enum V {
    Str(String),
    Bool(bool),
    Num(i64),
    List(Vec<V>),
}

#[derive(Debug, Default)]
pub struct Input {
    pub action: Option<V>,
    pub authority_verified: Option<V>,
    pub consent_state: Option<V>,
    pub consent_scope: Option<V>,
    pub prov_label: Option<V>,
    pub prov_digest: Option<V>,
    pub policy_revision: Option<V>,
}

#[derive(Debug, PartialEq, Eq)]
pub struct Decision {
    pub effect: &'static str,
    pub reason: &'static str,
}

fn allow(reason: &'static str) -> Decision {
    Decision { effect: "ALLOW_CLASSIFICATION_ONLY", reason }
}

fn deny(reason: &'static str) -> Decision {
    Decision { effect: "DENY", reason }
}

pub fn decide(i: &Input, current_revision: &str) -> Decision {
    let a = match &i.action {
        Some(V::Str(s)) if (1..=MAX_ACTION_CHARS).contains(&s.chars().count()) => s.as_str(),
        _ => return deny("malformed_input"),
    };
    if ALWAYS.contains(&a) {
        return allow("always_permitted");
    }
    if i.policy_revision != Some(V::Str(current_revision.to_string())) {
        return deny("stale_policy");
    }
    if i.authority_verified != Some(V::Bool(true)) {
        return deny("authority_unverified");
    }
    if i.consent_state != Some(V::Str("GRANTED".to_string())) {
        return deny("consent_absent");
    }
    let in_scope = match &i.consent_scope {
        Some(V::List(items)) => {
            items.iter().all(|x| matches!(x, V::Str(_)))
                && items.iter().any(|x| matches!(x, V::Str(s) if s == a))
        }
        _ => false,
    };
    if !in_scope {
        return deny("out_of_scope");
    }
    let label_ok = matches!(&i.prov_label, Some(V::Str(l)) if l == "CONFIRMED" || l == "UNRESOLVED");
    let digest_ok = matches!(&i.prov_digest, Some(V::Str(d)) if !d.is_empty());
    if !(label_ok && digest_ok) {
        return deny("provenance_missing");
    }
    allow("permitted_in_scope")
}

pub fn parse_value(tok: &str) -> Result<Option<V>, String> {
    if tok == "-" {
        return Ok(None);
    }
    let (kind, rest) = tok.split_once(':').ok_or_else(|| format!("bad token: {tok}"))?;
    match kind {
        "s" => Ok(Some(V::Str(rest.to_string()))),
        "b" => match rest {
            "true" => Ok(Some(V::Bool(true))),
            "false" => Ok(Some(V::Bool(false))),
            _ => Err("bad bool".to_string()),
        },
        "n" => rest.parse::<i64>().map(|n| Some(V::Num(n))).map_err(|e| e.to_string()),
        "l" => {
            let mut items = Vec::new();
            if !rest.is_empty() {
                for it in rest.split(',') {
                    if let Some(num) = it.strip_prefix('#') {
                        items.push(V::Num(num.parse::<i64>().map_err(|e| e.to_string())?));
                    } else {
                        items.push(V::Str(it.to_string()));
                    }
                }
            }
            Ok(Some(V::List(items)))
        }
        k if k.starts_with("s*") => {
            let n: usize = k[2..].parse().map_err(|_| "bad repeat".to_string())?;
            Ok(Some(V::Str(rest.repeat(n))))
        }
        _ => Err(format!("bad kind: {kind}")),
    }
}

pub struct Case {
    pub id: String,
    pub input: Input,
    pub expect_effect: String,
    pub expect_reason: String,
}

pub fn load_vectors(text: &str) -> Result<(String, Vec<Case>), String> {
    let mut revision: Option<String> = None;
    let mut cases = Vec::new();
    for line in text.lines() {
        if line.trim().is_empty() {
            continue;
        }
        if let Some(r) = line.strip_prefix("#current_revision|") {
            revision = Some(r.to_string());
            continue;
        }
        if line.starts_with('#') {
            continue;
        }
        let c: Vec<&str> = line.split('|').collect();
        if c.len() != 10 {
            return Err(format!("bad column count: {}", c[0]));
        }
        let input = Input {
            action: parse_value(c[1])?,
            authority_verified: parse_value(c[2])?,
            consent_state: parse_value(c[3])?,
            consent_scope: parse_value(c[4])?,
            prov_label: parse_value(c[5])?,
            prov_digest: parse_value(c[6])?,
            policy_revision: parse_value(c[7])?,
        };
        cases.push(Case {
            id: c[0].to_string(),
            input,
            expect_effect: c[8].to_string(),
            expect_reason: c[9].to_string(),
        });
    }
    Ok((revision.ok_or("missing #current_revision header")?, cases))
}

#[cfg(test)]
mod tests {
    use super::*;

    const VECTORS: &str = include_str!("../../../conformance/policy-fidelity/vectors.psv");

    #[test]
    fn conforms_to_all_shared_vectors() {
        let (rev, cases) = load_vectors(VECTORS).unwrap();
        assert_eq!(cases.len(), 28);
        for c in &cases {
            let d = decide(&c.input, &rev);
            assert_eq!(
                (d.effect, d.reason),
                (c.expect_effect.as_str(), c.expect_reason.as_str()),
                "vector {}",
                c.id
            );
        }
    }

    #[test]
    fn rejects_garbage_tokens() {
        for t in ["x", "b:maybe", "z:1", "n:1.5"] {
            assert!(parse_value(t).is_err());
        }
    }
}
