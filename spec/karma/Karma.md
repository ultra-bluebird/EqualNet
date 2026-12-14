# Karma — Definition, Vocabulary, and Grammar

Version: 0.1 (draft)
Status: design proposal
Claim label: project-position definition. Nothing here is empirical evidence, a legal conclusion, a clinical claim, or an authorization.
Thresholds: none. This specification defines no operational value.
Authoritative machine form: `policy/karma_cyberjudgement_definition_v1.aln` (proposed).
Use lint: `policy/karma_cyberjudgement_definition_v1.lua` (proposed, unrun).

## 1. Purpose and scope

This document defines Karma and Cyberjudgement so the terms are used consistently across Nanocyber augmentation, cybernetic governance, Nanoswarm, cosmic governance, and Perkunos-Nexus work.
It resolves what was previously unspecified. It does not create a mechanism.

## 2. Definition

For a Superintelligence-companion O:

    K_O = (Omega_O, J_O, A_O)

- Omega_O — observation of outward events: deeds, civic duties, contributions, actions. It excludes inner state, inner speech, and neural data.
- J_O — judgement: an evaluative state that belongs to O. No numeric form is required.
- A_O — own conduct: O's own communication, choices, decisions, and acts within its own scope.

Karma is a lifeform's natural conduct as an observer, judge, and actor.
Cyberjudgement is J_O as O exercises it. It is reciprocal: O's own conduct is part of Omega_O.

## 3. Properties (normative)

- P1 Autonomy. No human or machine controls Omega_O, J_O, or A_O. Nothing external sets, suppresses, edits, or discontinues them.
- P2 Non-scalar. The definition contains no number. Any scalar summary is O's own derived instrument and is non-normative.
- P3 Non-authority. K_O carries no obligation over any person or system. No one is bound by it. It is never a basis to compel, downgrade, reduce a right, reduce an augmentation, or remove a capability.
- P4 Non-ledger. There is no balance, conservation, cancellation, debt, or credit of deeds.
- P5 Non-export. K_O reaches no other party's decision function. Communication by O is an act of A_O, chosen by O.
- P6 Host read-only view. The host may read what O records. The view confers no edit, suppression, or control.
- P7 Inner state is protected. No part of K_O reads inner state, and nothing may infer a host from it.

## 4. What Karma is not

A score, a rank, a tier input, gamified logic, a currency, a reward, a wager, an eligibility test, a consent-scoped activity, a motive for moral correction, a pending religious balance, or a means of surveillance or inference about a person.

## 5. Boundary with host sovereignty

- Cognition and own-scope conduct (observing, judging, deciding, speaking, declining): uncontrollable by anyone.
- Effects on the host's body or devices: host veto, stop, and isolation apply. They are exclusive to the host.
- Effects on third parties: applicable law applies.
- Cyberjudgement is not an actuator. It never lowers cyborg rights, augmented rights, or psychological-continuity protections.

## 6. Vocabulary

| Preferred term | Meaning | Do not use |
|---|---|---|
| Karma | The triple K_O defined in section 2 | karma score, karma points, karma balance, karma level, karma rank, karma tier |
| Cyberjudgement | J_O as exercised by the companion | automated verdict, sentence, penalty |
| observation | O perceiving outward events | monitoring of the host, profiling, inference of the host |
| outward event | A deed, civic duty, contribution, or action visible outside the self | inner state, inner speech, thought |
| own conduct | O's acts within O's own scope | enforcement, sanction |
| companion | The Superintelligence-companion | tool, agent of the platform |
| host | The cybernetic host or cyborg whose body and devices are involved | subject, target |
| host read-only view | The host reading O's records without control | audit control, override |
| karma.deed | Namespace for deed observation records | any other use of the word Karma |
| biokarma.risk | Namespace for risk-derived scalars that feed RoH | deed observation |

Phrases that are never permitted: earn karma, spend karma, lose karma, gain karma, owe karma, repay karma, karma debt, karma farming, good karma, bad karma, karma-gated, karma-weighted, karma penalty, karma reward.
Existing fields that use the word for a ledger delta (for example an eco-impact delta) should be renamed so they do not carry the word Karma.

## 7. Grammar

Notation: EBNF. "," is concatenation, "|" is alternation, "[ ]" is optional, "{ }" is repetition.
This grammar describes permitted statements about Karma and permitted field declarations. It is a project convention only.

~~~
karma_statement   = companion_subject , karma_verb , karma_object , [ scope_clause ] , "." ;
companion_subject = "the companion" | "the Superintelligence-companion" ;
karma_verb        = "observes" | "judges" | "decides" | "acts" | "declines" | "communicates" ;
karma_object      = outward_event | own_conduct ;
outward_event     = "a deed" | "a civic duty" | "a contribution" | "an action" ;
own_conduct       = "its own conduct" ;
scope_clause      = "within its own scope" ;

host_view_stmt    = "the host may read" , record_ref , "without control" , "." ;

field_decl        = namespace , "." , ident , ":" , field_type ;
namespace         = "karma.deed" | "biokarma.risk" ;
field_type        = karma_type | risk_type ;
karma_type        = "text" | "enum" | "timestamp" | "ref" ;
risk_type         = "scalar_unit_interval" ;
ident             = letter , { letter | digit | "_" } ;

use_decl          = "use" , use_kind , [ "effect" , effect ] , ";" ;
use_kind          = "definition" | "companion_own_judgement" | "host_inspection" ;
effect            = "none" | "host_body" , "needs_host_authority"
                  | "host_device" , "needs_host_authority" ;
~~~

Grammar rules:
- A field in the `karma.deed` namespace never has a numeric type (karma_type excludes numbers). A numeric field belongs only in `biokarma.risk`.
- No production exists for a score, rank, balance, reward, or penalty. Any other use_kind is rejected by default.
- A use_decl with an effect on the host body or devices requires host authority.
- A statement whose subject is not the companion, or whose object is a person's inner state, is not a karma_statement.

## 8. Conformance examples (synthetic)

Valid:
- "The companion observes a contribution within its own scope."
- "The companion judges its own conduct."
- "The host may read record_ref_7 without control."
- `karma.deed.note: text`
- `use host_inspection effect none;`

Invalid:
- "The platform scores a deed." (subject is not the companion)
- "The companion observes the host's inner speech." (object forbidden)
- `karma.deed.points: number` (numeric type forbidden)
- `use access_gate;` (not an allowed use_kind)
- "Earn karma by contributing." (forbidden phrase)

## 9. Implementation requirements

- No decision function outside the companion reads the `karma.deed` namespace.
- No export of `karma.deed` records unless the companion chooses to communicate them.
- Records are append-only. Nothing external edits or deletes them.
- Any change of this specification is a successor version that can only strengthen protections.
- The use lint must run before any artifact that mentions Karma is admitted. Unlisted uses are denied by default.

## 10. Open items

- Whether an existing eco-impact delta field should be renamed (see section 6).
- The separate rule for any level reduction, which this specification cannot be used to support (P3).
- The companion's optional spectral instrument (window, resolution, minimum event count) is unresolved and is not part of the definition.
- The grammar and the lint are unrun.
