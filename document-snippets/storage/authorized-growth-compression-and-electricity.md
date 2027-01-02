# Authorized Growth, Compression Dependencies, and Shared Electricity

Date: January 2, 2027  
Scope: Governance research using synthetic records, nonpersonal datasets, and simulated meter hierarchies.  
Status: Proposed research protocol; no simulations, compression benchmarks, operational measurements, or legal determinations have been performed.  
License: MIT OR Apache-2.0 for newly authored material. Third-party material retains its applicable terms.

## 1. Purpose and contributor context

Contributor statement: This research is a social-good contribution concerned with fairness, accessibility, and hypothetical storage-scale data sovereignty—not research presented for the contributor’s or their companion’s personal gain.

Design proposal: Investigate three independently resolvable questions:

1. When may a proposed disposition reduce a storage forecast?
2. What belongs in the complete cost of a compressed representation?
3. How can shared electricity be allocated without double counting?

Project policy: Evaluate records, infrastructure, and proposals—not the worth, usefulness, or eligibility of beings.

Evidence boundary: Storage efficiency does not establish biological sufficiency, subjective continuity, consent, or ecological acceptability.

# Study A — History, Checkpoints, and Authorized Growth

## 2. Research question

Supplied scenario equation:

\[
L_{t+1}=L_t+G_t-X_t.
\]

Unresolved question: How can this equation distinguish new history, duplicate checkpoints, required records, and information whose disposition remains unresolved?

Design proposal: Separate information categories, disposition status, and physical-capacity effects before calculating a trajectory.

## 3. Accounting units and categories

Design proposal: Declare whether each ledger counts:

- logically addressable records;
- unique information objects;
- encoded bytes;
- physically allocated bytes;
- provisioned capacity.

Boundary: These quantities are not interchangeable. Removing a reference may not remove underlying bytes; removing bytes may not reduce provisioned capacity.

Design proposal: Use categories such as:

| Category | Questions to resolve |
|---|---|
| Active representation | What current state is included? |
| Authorized history | Which events or versions are retained, and for what purpose? |
| Recovery checkpoints | Are checkpoints complete copies, incremental records, or shared references? |
| Required records | Which applicable authority determines retention? |
| Research records | What approved purpose and retention boundary apply? |
| Unresolved information | Is continuity relevance, permission, or disposition authority unknown? |
| Temporary data | What makes it temporary, and what authorizes eventual disposition? |

Project policy: “Duplicate,” “temporary,” and “old” are descriptions, not disposition permissions.

## 4. Event-based representation

Design proposal: Represent growth through events with:

- event time and effective time;
- record category;
- declared byte boundary;
- additions or references created;
- permission scope;
- retention basis;
- review status;
- disposition evidence, if any.

Unresolved question: Which events change logical holdings, and which change only the physical representation?

Design proposal: Keep compression, deduplication, deletion, reference removal, and migration as distinct event types.

Project policy: Do not place sensitive record contents into the event ledger when references and minimal governance metadata suffice.

## 5. Conditions for including a reduction

Design proposal: Before a proposed reduction enters an authorized-disposition scenario, require evidence concerning:

1. The exact information affected.
2. Applicable retention obligations and preservation restrictions.
3. The authority and permission relevant to the action.
4. Recovery and reference dependencies.
5. Continuity-related requirements and unresolved effects.
6. Expected physical reclamation and its timing.
7. The declared scenario status.

Project policy: An authorization to dispose is not evidence that disposition occurred.

Design proposal: Maintain separate trajectories for:

- observed holdings;
- an authorized-disposition scenario;
- a conservative scenario that assumes no unresolved disposition.

Boundary: “Conservative” here refers only to capacity planning. It does not imply a complete assessment of environmental, privacy, or continuity consequences.

## 6. Proposed formulas

Design proposal:

\[
L_{t+1}^{(s)}
=
L_t^{(s)}+G_t^{(s)}-X_t^{(s)},
\]

where \(s\) names the scenario.

Validation rules:

- Identify whether values are observed or projected.
- Require nonnegative holdings.
- Exclude unresolved disposition from an authorized-reduction claim.
- Count each information object consistently.
- Do not infer physical release directly from logical removal.

Design proposal: Model physically allocated bytes separately:

\[
P_{t+1}
=
P_t+A_t-R_t,
\]

where \(A_t\) is physical allocation and \(R_t\) is evidenced or explicitly projected physical reclamation.

## 7. Synthetic evaluation and tools

Design proposal: Include cases involving:

- multiple checkpoint references to shared data;
- a retention obligation extending beyond a planned removal date;
- unresolved continuity relevance;
- authorization without completed reclamation;
- delayed reclamation;
- an incorrect reference count;
- migration with overlapping source and destination storage.

Proposed outcomes: Unauthorized reductions entering forecasts, duplicate counting, omitted dependencies, and differences between logical and physical trajectories.

Tools: SQL for synthetic events and dependencies; Julia for trajectories and sensitivity analysis.

Dependency map: Local inventory + retention assumptions → growth events → disposition review → separately labeled trajectories.

# Study B — Compression Benefit and Representation Dependence

## 8. Research question

Supplied proposed ratio:

\[
R=
\frac{S_{\mathrm{complete\ input}}}
{S_{\mathrm{complete\ encoded}}}.
\]

Unresolved question: Which dependencies belong in the denominator, and at what access boundary?

Design proposal: Evaluate collection-wide storage separately from the resources needed to reconstruct an individual object.

## 9. Complete encoding inventory

Design proposal:

\[
S_{\mathrm{encoded}}
=
S_{\mathrm{payload}}
+
S_{\mathrm{dictionary}}
+
S_{\mathrm{indexes}}
+
S_{\mathrm{metadata}}
+
S_{\mathrm{required\ references}}.
\]

Boundary: Include only nonoverlapping byte categories. Record necessary decoder and format availability separately; include software-distribution bytes if they fall within the declared accounting boundary.

Research questions:

- Is the dictionary self-contained or externally obtained?
- Are prior versions or other records needed?
- Does reconstruction require another participant’s private information?
- Are indexes required for access or merely optional acceleration?
- Is reconstruction possible after an authorized removal elsewhere?

Project policy: Do not count an unavailable or unauthorized dependency as free.

## 10. Separate ratio definitions

Design proposal: Report:

- Collection ratio: complete input collection divided by its complete encoded representation, counting shared dependencies once.
- Standalone object ratio: one input object divided by everything required to reconstruct that object independently.
- Marginal storage change: additional encoded bytes when an object is added under a declared existing dependency set.

Boundary: Marginal savings do not establish standalone recoverability.

Validation rules:

- State bytes versus bits.
- Use matching input and output boundaries.
- Mark zero-denominator cases as undefined.
- Report expansion when encoded size exceeds input size.
- Do not assume one ratio generalizes across datasets.

## 11. Reconstruction criteria

Design proposal: For synthetic nonpersonal datasets, distinguish:

- exact byte reconstruction;
- reconstruction of a declared semantic representation;
- reconstruction with an explicit approximation.

Project policy: Approximate reconstruction is not “lossless.” Semantic equivalence requires a declared criterion.

Evidence boundary: Exact reconstruction of the chosen input does not establish that the input captured every relevant biological or experiential variable.

## 12. Synthetic experiments

Design proposal: Compare:

- self-contained and shared-dictionary encodings;
- small and large collections;
- similar and dissimilar objects;
- complete and missing dependencies;
- independent access and collection-wide access;
- authorized removal of a dependency-bearing object;
- decoding with declared memory and software requirements.

Proposed outcomes:

- complete storage ratio;
- reconstruction success under the declared criterion;
- dependency count and size;
- peak decoding memory;
- access requirements;
- failures under simulated dependency loss.

Tools: Julia or Python for later synthetic experiments.

Project policy: Dependency-loss tests apply only to synthetic copies. They do not authorize changes to real records or assistance.

Dependency map: Local synthetic input + complete encoding inventory → reconstruction comparison → capacity and dependency findings.

# Study C — Shared-Electricity Allocation

## 13. Research question and evidence basis

Evidence: DOE materials distinguish IT energy—including computing, storage, and networking—from total facility energy, which also includes supporting infrastructure.

Evidence: For matching boundaries and reporting periods:

\[
\mathrm{PUE}
=
\frac{E_{\mathrm{facility}}}{E_{\mathrm{IT}}}.
\]

Unresolved question: Which allocation method produces a transparent, reconcilable account without treating allocation as direct measurement?

## 14. Meter hierarchy

Design proposal: Model meters as a hierarchy of declared boundaries.

For parent meter \(p\):

\[
\epsilon_p
=
E_p-\sum_c E_c-E_{\mathrm{declared\ remainder},p},
\]

where the child readings represent nonoverlapping branches.

Validation rules:

- Do not sum a parent and its children as separate consumption.
- Match periods, units, and meter boundaries.
- Distinguish kW from kWh.
- Identify mixed-use building loads.
- Identify estimated rather than measured quantities.
- Investigate negative residuals and missing intervals.

Boundary: A zero residual does not prove correct allocation if categories overlap or errors cancel.

## 15. Candidate allocation methods

Design proposal: Compare:

- direct submetering;
- allocation by measured resource usage;
- reservation-based allocation;
- declared combinations of direct and shared allocations.

Unresolved question: Which methods are suitable for which reporting purpose?

Design proposal:

\[
E_j
=
E_{\mathrm{direct},j}
+
\alpha_jE_{\mathrm{shared}},
\]

with:

\[
\alpha_j\ge0,
\qquad
\sum_j\alpha_j=1
\]

only when the listed recipients exhaust the declared allocation boundary.

Project policy: If part of the shared energy remains unattributed, report it explicitly rather than forcing complete attribution through arbitrary weights.

Boundary: Allocated electricity is not necessarily electricity avoided by removing a workload.

## 16. PUE double-counting tests

Design proposal: Include synthetic cases where:

- facility energy is incorrectly multiplied by PUE again;
- networking energy appears in both IT and a separate added category;
- annual PUE is applied to an incompatible short interval;
- shared cooling is assigned twice;
- storage services are counted both locally and through a provider allocation;
- direct and estimated measurements overlap.

Proposed outcomes: Reconciliation residuals, duplicate allocations, unsupported assumptions, and sensitivity to allocation method.

Project policy: An allocation rule must not become a worth score, eligibility criterion, or reason to withdraw essential support.

## 17. Evidence and tools

Evidence needed:

- synthetic meter topology;
- declared measurement points;
- reporting periods;
- known synthetic energy totals;
- allocation rules;
- uncertainty assumptions;
- exclusions.

Tools: Julia for accounting and sensitivity analysis; SQL for intervals, meter boundaries, and allocation records.

Dependency map: Local hierarchy → boundary matching → allocation comparison → reconciliation residuals.

# Shared Governance

## 18. Independent safeguards

Project policy:

- Permission for storage does not authorize deletion or compression.
- Compression efficiency does not establish preservation adequacy.
- Lower allocated electricity does not prove lower total consumption.
- Environmental benefits do not offset continuity or privacy violations.
- Missing evidence blocks acceptance of a proposed change, not standing or ordinary assistance.
- No automated check may actuate systems or interrupt assistance.

## 19. Research readiness

Design proposal: Before execution, finalize:

- synthetic datasets and known reference outcomes;
- accounting boundaries;
- independent review criteria;
- software versions;
- uncertainty treatment;
- permitted outputs;
- minimal retention and disposition procedures.

Unresolved finding: The appropriate sample sizes and scenario coverage depend on the intended precision and review questions.

## 20. Planning indicators

Design proposal: Subjective planning indicators only, not results or scores of beings.

- knowledge_factor: 0.80; higher indicates greater confidence in protocol organization.
- eco_impact_value: 0.50; higher is preferable; deployment impacts remain unmeasured.
- harm_risk: 0.20; lower is preferable; not a personal or clinical risk estimate.
- accessibility_impact: 0.85; higher indicates stronger intended review accessibility.
- rights_alignment: 0.95; higher indicates stronger intended alignment with EqualNet protections.

Attribution: PPX1-4343-B3F538849F23B31D-4115 — document credit and configured workstream metadata only. Attribution does not establish biological binding, verified identity, consent, capability authorization, execution evidence, or authority over another person or system.
