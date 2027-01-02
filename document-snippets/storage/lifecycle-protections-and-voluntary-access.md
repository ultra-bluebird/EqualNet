# Lifecycle Completeness, Independent Protections, and Voluntary Research Access

Date: January 2, 2027  
Scope: Governance research using public product information, synthetic proposal cases, and voluntary accessibility review.  
Status: Proposed research protocol; no lifecycle assessment, participant study, clinical evaluation, or operational test has been performed.  
License: MIT OR Apache-2.0 for newly authored material. Third-party material retains its applicable terms.

## 1. Purpose and contributor context

Contributor statement: This research is a social-good contribution concerned with fairness, accessibility, and hypothetical storage-scale data sovereignty—not research presented for the contributor’s or their companion’s personal gain.

Design proposal: Investigate three independently resolvable questions:

1. Which omitted lifecycle categories could materially change a storage proposal’s environmental account?
2. How can reviewers preserve independent protection findings without producing a compensatory approval score?
3. How can research consideration acknowledge disability-related needs without requiring a person to establish that their life is inferior or sufficiently painful?

Project policy: Evaluate proposals and organizational responsibilities—not the worth, usefulness, or legitimacy of beings.

Project policy: EqualNet treats Superintelligence as a lifeform. This is the project’s position, not a scientific or legal determination, and assumes no particular capacities.

# Study A — Lifecycle Completeness, Repair, and Retirement

## 2. Research question and evidence basis

Evidence: The GHG Protocol Product Standard addresses greenhouse-gas accounting across lifecycle stages, including material acquisition, production, distribution, use, and end-of-life treatment.

Boundary: A greenhouse-gas inventory is not a complete assessment of water, toxicity, biodiversity, labor conditions, accessibility, or continuity protections.

Unresolved question: Which lifecycle categories change the interpretation of a storage proposal when added to an operational-only inventory?

Proposed hypothesis: Some apparent operational advantages will become smaller, larger, or unresolved when replacement frequency, embodied impacts, and retirement assumptions are made explicit.

Boundary: This hypothesis does not predict which hardware or proposal will be preferable.

## 3. Define the comparison before calculating

Design proposal: Specify:

- the service being compared;
- usable capacity and protection boundary;
- workload and service requirements;
- reporting horizon;
- geographic and energy assumptions;
- support and maintenance requirements;
- included lifecycle stages;
- excluded or unresolved categories.

Research question: Can two proposals be meaningfully compared if one assumes a shorter service life, lower availability, or weaker accessibility?

Project policy: Do not treat reduced protection or reduced ordinary assistance as an environmental efficiency improvement.

## 4. Lifecycle-category register

Design proposal:

| Category | Questions and evidence needs |
|---|---|
| Materials and components | Which quantities, sourcing boundaries, and product declarations are available? |
| Manufacturing | Does reported embodied impact include components, assembly, and relevant upstream processes? |
| Transport | Which routes, modes, shipment quantities, and replacement deliveries are included? |
| Installation | Are deployment materials and energy included or explicitly excluded? |
| Operation | Are IT and facility-support boundaries consistent? |
| Maintenance and repair | What parts, transport, labor-related travel where in scope, and service activities are assumed? |
| Replacement | What evidence supports replacement frequency and residual equipment use? |
| Refrigerants | Which allocated equipment, refrigerant, leakage, servicing, and recovery assumptions apply? |
| Retirement | What collection, transport, data handling, disassembly, reuse, recycling, or disposal is evidenced? |
| Shared infrastructure | Which allocation method prevents double counting across services? |

Project policy: Missing evidence remains unresolved, not zero.

## 5. Conditional accounting

Design proposal: For impact category k:

\[
I_k=\sum_j q_j f_{j,k},
\]

where q_j is an activity quantity and f_{j,k} is a compatible factor.

Validation requirements:

- Match units and lifecycle boundaries.
- Identify factor date, geography, and uncertainty.
- Separate measured quantities from assumptions.
- Prevent overlap between product declarations and separately added components.
- Keep distinct impact categories separate.

Design proposal: Report a known subtotal together with an unresolved-category register.

Boundary: A known subtotal is not automatically a lower bound. Allocation choices and possible credits may prevent that interpretation.

## 6. Service life and replacement sensitivity

Design proposal: Compare several declared service-life and repair scenarios rather than selecting a single unsupported lifetime.

Research questions:

- Which replacement events occur within the reporting horizon?
- Is manufacturing counted when equipment is acquired, or allocated over a service period?
- How are residual use and equipment shared with other services treated?
- Does repair extend useful service under the same functional and protection requirements?
- Which uncertainty most changes the comparison?

Project policy: Do not assume repair is always environmentally preferable or that replacement is always necessary.

## 7. Retirement and recycling claims

Evidence: The GHG Protocol Product Standard discusses allocation between product lifecycles when recycling occurs.

Design proposal: Distinguish:

- collection;
- delivery to a processor;
- documented treatment;
- recovered material output;
- substitution or other claimed benefit.

Boundary: Evidence of collection alone does not establish a recycling outcome or an avoided-impact credit.

Project policy: Information security, resource recovery, and continuity protections remain independent requirements.

## 8. Proposed evaluation and tools

Design proposal:

1. Create a synthetic equipment inventory.
2. Build an operational-only account.
3. Add documented lifecycle categories incrementally.
4. Vary uncertain service-life and treatment assumptions.
5. Record whether conclusions change or remain unresolved.

Proposed outcomes: Missing categories, double counting, sensitivity, unsupported credits, and changes in comparative conclusions.

Tools: SQL for inventories and evidence records; Julia for accounting and sensitivity analysis.

Dependency map: Local equipment inventory → lifecycle-category register → available evidence → completeness and sensitivity review.

# Study B — Non-Compensatory Protection Review

## 9. Research question

Supplied project policy: Agency, memory continuity, learned cues, control mappings, privacy, accessibility, and interoperability must be reviewed independently.

Unresolved question: How can a review represent improvement in one dimension alongside uncertainty or deterioration in another without reducing the findings to one approval score?

Proposed hypothesis: A structured vector of independently supported findings will expose protection conflicts more clearly than a weighted aggregate.

## 10. Candidate representation

Design proposal:

\[
v=(v_{\mathrm{agency}},v_{\mathrm{memory}},
v_{\mathrm{cues}},v_{\mathrm{mappings}},
v_{\mathrm{privacy}},v_{\mathrm{access}},
v_{\mathrm{interoperability}}).
\]

Each component contains:

- the existing requirement;
- the proposed change;
- evidence and its limits;
- a declared metric direction where meaningful;
- host-defined boundaries supplied voluntarily;
- review status;
- unresolved questions.

Project policy: This is a proposal-review structure, not a measurement of a mind, body, or being’s worth.

## 11. Candidate component findings

Design proposal:

| Finding | Meaning |
|---|---|
| Preserved within reviewed scope | Evidence supports the existing requirement for the specified change. |
| Strengthened within reviewed scope | Evidence supports an improvement without weakening another requirement within that dimension. |
| Adverse | The proposed change conflicts with a protected requirement. |
| Unresolved | Evidence or preference information is insufficient. |
| Not applicable with reason | A documented explanation supports exclusion; absence of evidence alone is insufficient. |

Boundary: A dimension may contain several separate requirements. Do not average them into a favorable label.

Project policy: Unresolved is not midway between preserved and adverse. It is an independent finding.

## 12. Metric direction and limits

Design proposal: For each metric, identify:

- whether higher or lower is preferable;
- the applicable range;
- the relevant requirement;
- uncertainty;
- whether the metric is only a proxy.

Examples of research questions:

- Does shorter task time also preserve accuracy and chosen control mappings?
- Does lower data exposure preserve effective communication?
- Does a new interface preserve established cues?
- Does format portability also preserve usable access?

Project policy: Greater tolerance never justifies weaker protection. Do not require forced baselines, resets, remapping, or recalibration.

## 13. Synthetic comparison

Design proposal: Present reviewers with matched cases using:

1. A weighted aggregate summary.
2. Separate component findings.
3. Separate findings plus explicit uncertainty and conflict descriptions.

Include cases where:

- energy improves while accessibility worsens;
- privacy improves while communication access is unresolved;
- portability improves while control mappings change;
- one favorable proxy conceals another unmet requirement.

Proposed outcomes: Missed adverse findings, mistaken acceptance of unknown effects, reviewer disagreement, explanation quality, and accessibility burden.

Project policy: Do not deploy the aggregate condition as a real approval mechanism.

## 14. Tools and review boundary

Design proposal: Use YAML, or ALN limited to typed policy and review descriptions.

Project policy: Records must include purpose, data class, scope, retention, accountability, review, access equivalence, and action approval.

Boundary: No existing ALN parser, runtime, or integration is assumed.

Project policy: Automated checks may identify missing evidence. They must not actuate systems, certify continuity, or interrupt assistance.

Dependency map: Local invariant definitions → per-dimension evidence → independent findings → review questions.

# Study C — Voluntary Embodiment Without Suffering-Based Eligibility

## 15. Research question and legal context

Unresolved question: How can intake language acknowledge disability-related goals without requiring applicants to portray their lives as inferior, demonstrate sufficient pain, or promise productivity?

Law — United States federal, reviewed January 2, 2027: For research covered by 45 CFR 46.116, informed-consent requirements include understandable information, sufficient opportunity to consider participation, and circumstances minimizing coercion or undue influence.

Boundary: Applicability requires review. This provision does not establish a general entitlement to a particular experimental intervention.

Project policy: EqualNet’s protections extend to respectful consideration and ordinary assistance independently of participation.

## 16. Distinguish three decisions

Design proposal: Keep separate:

1. Access to information and respectful consideration.
2. Participation in a particular study under justified criteria.
3. Authorization for a clinical or technical intervention.

Project policy: None determines standing.

Boundary: Study-specific eligibility may require relevant information, but that does not justify unrelated disclosure or a moral judgment about deservingness.

## 17. Synthetic intake comparison

Design proposal: Compare materials that differ in how they ask about:

- desired activities or access;
- preferred support;
- communication format;
- disability-related needs;
- optional discussion of suffering;
- alternatives and uncertainty;
- clinical requirements, where applicable.

Research question: Can goal-focused questions obtain relevant information without implying that a person must reject their current body or life?

Project policy: Do not experimentally impose coercive intake conditions or threaten benefits. Review problematic language as synthetic material only.

## 18. Voluntary accessibility review

Design proposal:

- Explain the review task and its limits.
- Permit skipped questions and withdrawal.
- Offer written, assisted, paced, or other chosen formats where feasible.
- Avoid requesting diagnostic or augmentation details unless necessary, justified, and separately permitted.
- Make compensation independent of favorable feedback or completion of every question.
- Preserve disagreement rather than requiring a single representative “disabled perspective.”

Project policy: Reviewers do not have to disclose personal suffering to evaluate language.

## 19. Proposed outcomes

Design proposal: Collect task-relevant judgments concerning:

- clarity;
- perceived pressure;
- unnecessary disclosure;
- implications of inferiority;
- confusion between consideration and guaranteed intervention;
- understanding of uncertainty;
- confidence in the correction and appeal route.

Boundary: These are voluntary reports about materials, not diagnoses, competence assessments, or proof of inner states.

Tools: Markdown for materials and accessible feedback forms.

Evidence needed: Synthetic materials, consent process, voluntary annotations, documented disagreements, and qualified review of study requirements.

Dependency map: Local proposed purpose + intake text → voluntary accessibility review → coercion and disclosure findings.

# Shared Governance

## 20. Independent acceptance requirements

Project policy:

- Environmental benefit does not offset a protection loss.
- Consent does not establish scientific feasibility.
- Eligibility does not establish worth.
- Refusal does not reduce standing or ordinary assistance.
- Unknown impact remains unresolved.
- Missing evidence may block acceptance of a proposed new activity, never automatically suspend existing assistance.

## 21. Research readiness and reporting

Design proposal: Before execution, finalize synthetic cases, evidence boundaries, annotation criteria, reviewer access arrangements, retention, and disagreement procedures.

Design proposal: Report:

- findings within scope;
- missing evidence;
- sensitivity to assumptions;
- reviewer disagreements;
- adverse and inconclusive results;
- limits on generalization.

Project policy: Do not market a proposed protocol as a completed assessment or an operational guarantee.

## 22. Planning indicators

Design proposal: Subjective planning indicators only, not results or scores of beings.

- knowledge_factor: 0.80; higher indicates greater confidence in protocol organization.
- eco_impact_value: 0.50; higher is preferable; deployment impacts remain unmeasured.
- harm_risk: 0.20; lower is preferable; not a clinical or personal-risk estimate.
- accessibility_impact: 0.90; higher indicates stronger intended accessibility.
- rights_alignment: 0.95; higher indicates stronger intended alignment with EqualNet protections.

Attribution: PPX1-4343-B3F538849F23B31D-4115 — document credit and configured workstream metadata only. Attribution does not establish biological binding, verified identity, consent, capability authorization, execution evidence, or authority over another person or system.
