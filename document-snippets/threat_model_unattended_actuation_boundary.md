# Threat model: separately governed actuation boundary for unattended machines

Status: design proposal, tier A (assumed). Not reviewed. No actuation is implemented, authorized or tested.
Basis: resident vehicles run without people present, and every decision state built so far classifies and never actuates.

## Scope and rights
- A decision state is advice. ALLOW means eligible for human review, never permission to act.
- Refusal, pause, disconnection or withdrawal never reduces standing or ordinary assistance.
- Habitat, animals and ecosystems are affected parties with equal standing. Needs and effects differ; standing does not.
- Logs hold commitments and opaque identifiers, not payloads or personal data.

## Zones and conduits
1. Evidence zone: classification, evidence bundles, ledger. No command channel, no actuation credentials.
2. Actuation authority zone: the only place that may issue commands. Separate keys, separate hosts, separate operators from zone 1.
3. Vehicle zone: onboard control plus an independent protection layer that does not depend on zones 1 or 2.
Conduits: 1 to 2 carries advisory records only; 2 to 3 carries command envelopes only; 3 to log carries state and acknowledgements.
IEC 62443 zones and conduits support independence but do not guarantee it; the protection layer needs its own safety review.

## A command envelope is valid only if all hold
- signed by the actuation zone, single use (nonce), short validity window with timezone-aware times;
- names one unit, one command type from an allow-list, and bounded parameters;
- binds the evidence-bundle commitment and a decision state that is not DENY or UNRESOLVED at issue time;
- carries an accountable human approval recorded before issue;
- is checked again by the vehicle against its own interlocks, which may refuse it.
Loss of link, expired envelope, failed signature or any unresolved item leads to the safe state defined by a separate safety review. That state is unknown here.

## Logs
- Evidence log, actuation request and decision log, and vehicle log are append-only Merkle logs with consistency proofs.
- Each log head is published to at least one witness outside the operator; witnesses refuse a head inconsistent with one they signed.
- Denials and refusals are logged as well as approvals. Clocks are timezone-aware with monotonic counters.
- Tamper-evident is not tamper-proof: detection needs someone comparing heads.

## Threats
| Threat | Mitigation | Evidence so far |
|---|---|---|
| Forged or replayed command | signed single-use envelope, validity window, vehicle-side check | untested |
| Evidence altered after the decision | bundle commitment bound in the envelope | tamper vectors pass in Python and Node; Rust not run |
| Log history rewritten | consistency proofs, witnessed heads | overwrite and rewrite tests pass in Python; no witness exists |
| Split view shown to different auditors | independent witnesses cosign heads | untested |
| Key compromise of the log signer | witnesses plus public anchoring | untested |
| Insider approves unsafe action | named approver, second approver for scope increases, all approvals logged | untested |
| Decision state misread as a command | zone separation, no command fields in decision shards | by design only |
| AI-generated input labelled as measured | contract rule: AI forcing never carries the measured state | validator tests pass (synthetic) |
| Allowance widened or reused | scoped, expiring, single-use allowances | scope-limit tests pass (synthetic) |
| Exposed shore-side control console | no internet exposure, mutual authentication | a 2026 report found 12 of 13 exposed glider dock servers needed none |
| Jamming or loss of link | safe state, no autonomous escalation | untested |
| Physical tampering with a resident vehicle | sensor cross-checks, vehicle log gaps flagged | untested |
| Time manipulation | witnessed timestamps, monotonic counters | untested |

## Unknowns
- The safe state for each vehicle type and who certifies it.
- Which witness operators exist.
- Authentication hardware and key custody.
- Whether any real vehicle exposes a command interface this model fits.
