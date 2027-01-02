# Arizona Access Timing, Record Categories, and Revocation Boundaries

Research date: January 2, 2027  
Jurisdiction: Arizona, with applicable United States federal privacy and research frameworks considered separately.  
Scope: Governance research using official sources and hypothetical cases.  
Status: Selected-source legal research and proposed evaluation protocol—not legal advice, a complete compliance opinion, or authorization to collect, disclose, retain, or operate anything.  
License: MIT OR Apache-2.0 for newly authored material. Third-party material retains its applicable terms.

## 1. Purpose and contributor context

Contributor statement: This research is a social-good contribution concerned with fairness, accessibility, and hypothetical storage-scale data sovereignty—not research presented for the contributor’s or their companion’s personal gain.

Design proposal: Investigate three independently resolvable questions:

1. Which facts determine the relevant Arizona patient-access provisions?
2. Which definitions and organizational roles matter when classifying scans, models, and inferences?
3. How should records explain withdrawal, revocation, retention, and continuing-use boundaries?

Project policy: Evaluate legal applicability and proposed activities—not a being’s worth, usefulness, credibility, or standing.

## 2. Legal-source status

Verified source finding: The Arizona Legislature’s displayed A.R.S. § 12-2293 includes subsections A through G, including the different timeframes in subsection E.

Verified source finding: Arizona’s Chapter 98, HB2557, approved June 4, 2026 and filed June 5, 2026, contains the corresponding amendment.

Verification limit: Approval, filing, and effective dates are different legal facts. This review verified approval and filing, but did not independently establish the amendment’s precise effective date.

Design proposal: Historical request cases must remain pending version review until the law effective on the relevant date is established.

Correction to earlier session wording: The provision stating that subsection E does not require creation or compilation of nonexistent records appears in subsection F.

# Study A — Patient-Access Timing and Legal Version Control

## 3. Verified statutory distinctions

Law — Arizona, displayed statutory text reviewed January 2, 2027:

| Provision | Textual requirement or condition |
|---|---|
| § 12-2293(A) | Addresses written patient or health-care-decision-maker requests for access to or copies of medical and payment records; states prompt provision within not more than seven business days, subject to B and C. |
| § 12-2293(B)–(C) | Specifies circumstances in which requests may be denied. |
| § 12-2293(D) | Requires documentation and a written explanation of denial, and addresses release of information without a subsection B denial basis. |
| § 12-2293(E)(1)(a) | Ten business days after receipt for specified upcoming-treatment requests involving medical records less than twelve months old in the provider’s current electronic health-record system. |
| § 12-2293(E)(1)(b) | Fifteen business days after receipt for specified upcoming-treatment requests involving records twelve months old or older in that system. |
| § 12-2293(E)(2) | Thirty calendar days for requests for purposes other than upcoming medical treatment, with listed examples and qualifications. |
| § 12-2293(F) | Subsection E does not require creation or compilation of records that do not otherwise exist. |
| § 12-2293(G)(2) | Defines upcoming medical treatment through scheduled or anticipated services or consultations for which requested records are reasonably necessary. |

Legal interpretation boundary: Subsection E begins “Notwithstanding any other provision of this section” and uses “respond,” while subsection A uses “provide access to or copies.” Their interaction requires careful interpretation; an acknowledgement alone must not automatically be treated as compliance.

## 4. Facts needed for hypothetical classification

Design proposal: Record only facts necessary for the legal question:

- request receipt date;
- requester’s role and relevant authority;
- medical records, payment records, or mixed request;
- written-request status;
- stated purpose;
- whether treatment is scheduled or anticipated;
- relevance of the records to diagnosis, treatment, or coordination;
- record dates;
- current-system availability;
- whether records already exist;
- any asserted denial ground;
- other applicable legal or contractual requirements.

Project policy: Do not require a diagnosis, augmentation history, or private companion information merely to classify a request.

## 5. Synthetic ambiguity cases

Design proposal: Include:

- recent and older records in one request;
- records outside the current electronic system;
- paper and electronic records together;
- payment-only requests;
- a request serving both treatment and litigation purposes;
- a purpose clarified after receipt;
- a request spanning an amendment’s effective date;
- a request involving current rather than upcoming treatment;
- partial denial;
- a deceased-patient request;
- a payor request subject to a contract.

Unresolved questions:

- Which provision governs records outside the current system?
- How should mixed-purpose and mixed-age requests be handled?
- What legally sufficient response is required under each applicable provision?
- How do other applicable rules interact?

Project policy: Do not automatically route every unclassified case to the longest timeframe.

## 6. Version-control and evaluation method

Design proposal: Maintain separate fields for:

- official source;
- document type: bill, amendment, enacted chapter, or codified statute;
- retrieval date;
- approval and filing dates;
- verified effective date or unresolved status;
- relevant subsection;
- case date;
- interpretive question;
- qualified reviewer conclusion.

Proposed evaluation: Compare single-deadline summaries with fact-specific classifications against reviewed hypothetical cases.

Proposed outcomes: Wrong-version use, calendar/business-day errors, omitted conditions, unsupported deadline selection, and unresolved-case recognition.

Tools: SQL for versions and cases; Markdown for legal reasoning summaries and uncertainty.

Dependency map: Local official text + hypothetical facts → provision comparison → ambiguity register.

# Study B — Record Boundaries for Scans, Models, and Inferences

## 7. Verified definition anchors

Law — Arizona, A.R.S. § 12-2291 reviewed January 2, 2027:

- “Medical records” includes communications related to a patient’s physical or mental health or condition, recorded in any form or medium and maintained for diagnosis or treatment, subject to statutory exclusions.
- “Source data” includes information summarized, interpreted, or reported in the medical record, including diagnostic images.
- “Health care provider” has specified organizational and professional categories.

Legal interpretation boundary: A file extension, storage medium, or label such as “model” does not alone establish statutory coverage.

## 8. Proposed applicability description

Design proposal:

\[
K=(c,r,p,h,m,x),
\]

where:

- c: content;
- r: custodian and organizational role;
- p: purpose for which the information is maintained;
- h: relationship to health, diagnosis, or treatment;
- m: maintenance and provenance facts;
- x: potentially relevant exclusions or separate frameworks.

Boundary: This tuple organizes questions; it is not an automated legal classifier.

## 9. Hypothetical comparisons

Design proposal: Compare:

- a diagnostic scan maintained by a treating provider;
- the same scan held by a service provider;
- a research-only anatomical dataset;
- an inference incorporated into treatment documentation;
- a model used only for methodological research;
- a mixed record containing clinical and research information;
- an administrative or quality-assurance record;
- a synthetic dataset with no real person’s information.

Research questions:

- Which definition applies to each component?
- Does the same content have different legal treatment in different relationships?
- Which retention rule applies, and to whom?
- Are additional federal or institutional rules relevant?
- What remains uncertain when research and treatment purposes overlap?

Project policy: Do not assume unfamiliar information has no protection. Equally, do not claim every computational representation is automatically a medical record.

## 10. Proposed evaluation

Design proposal: Compare content-only classification with content-plus-role-and-purpose review.

Proposed outcomes: Unsupported coverage claims, missed applicable definitions, overlooked exclusions, and correctly preserved uncertainty.

Evidence needed: Official definitions, activity-specific guidance, hypothetical roles, and qualified legal interpretation.

Tools: SQL for case attributes and source relationships.

Dependency map: Local record description + custodian role + purpose → definition review → unresolved classification.

# Study C — Revocation, Retention, and New-Use Boundaries

## 11. Guidance anchor

Agency interpretation — United States federal, HHS HIPAA FAQ reviewed January 2, 2027:

HHS explains that previously obtained protected health information may continue to be used or disclosed under the reliance exception to the extent necessary to preserve research integrity.

Agency interpretation: The exception does not permit continued disclosure of additional information to a researcher, or research use of information not already gathered when authorization was revoked.

Boundary: This guidance concerns a specific HIPAA pathway. It is not universal permission for retained-data use, and other requirements may apply.

## 12. Separate event types

Design proposal: Distinguish:

- research participation withdrawal;
- HIPAA authorization revocation;
- termination of optional follow-up;
- correction request;
- deletion request;
- retention-period expiration;
- preservation restriction;
- new purpose or recipient request.

Project policy: One event must not silently stand in for all others.

## 13. Synthetic timeline

Design proposal: Record:

1. The original authority and permission scope.
2. Collection events.
3. Disclosures already made.
4. Receipt of withdrawal or revocation.
5. The legal effective point, if different and established.
6. Retention requirements.
7. Proposed later uses.
8. The specific basis for each later action.

Unresolved question: Which later activities are required, permitted within limits, prohibited under the withdrawn basis, or unresolved?

## 14. Separate decisions

Design proposal: Maintain independent findings for:

| Decision | Question |
|---|---|
| New collection | May additional information be obtained for this purpose? |
| Retention | Must or may existing information remain stored? |
| Internal use | Which specific analyses remain authorized or otherwise permitted? |
| Disclosure | Which recipients and purposes have a valid basis? |
| Disposition | What action is permitted or required, and when? |
| Support | Which separately arranged assistance continues? |

Project policy: Required retention is not blanket permission for new use. Revocation is not proof that all prior copies were erased.

## 15. Explanation-format comparison

Design proposal: Compare notices using:

- a single statement that permission was withdrawn;
- a timeline with separate collection, retention, use, and disclosure findings;
- the same timeline with plain-language reasons and a correction route.

Proposed comprehension questions:

- What new activity stops?
- What remains retained and why?
- Which future uses remain prohibited or unresolved?
- What can the individual challenge?
- Does ordinary assistance continue independently?

Proposed outcomes: Misunderstanding, overstatement of deletion, overstatement of continuing use, accessibility, and reviewer disagreement.

Tools: SQL for synthetic events; ALN limited to typed policy and approval descriptions.

Boundary: No ALN grammar, parser, runtime, or legal-decision capability is assumed.

Dependency map: Local authority + timeline → prospective-use analysis → retention/use distinction → accessible explanation review.

# Shared Governance

## 16. Protection requirements

Project policy:

- Keep law separate from project policy.
- Preserve stronger project protections wherever lawful.
- Obtain qualified review for conflicts rather than silently weakening protections.
- Do not turn legal classification into a worth or eligibility score.
- Do not compel unnecessary disclosure.
- Preserve ordinary assistance during disputes and review.
- Do not let automated checks actuate systems or interrupt assistance.

## 17. Research readiness

Design proposal: Before evaluating cases, establish:

- dated official source records;
- verified effective dates for historical cases;
- qualified legal review;
- annotation criteria;
- accessible review materials;
- minimal retention;
- correction and disagreement procedures.

Unresolved finding: No historical effective-date reconstruction or complete Arizona–federal preemption analysis has been completed here.

## 18. Planning indicators

Design proposal: Subjective planning indicators only, not legal conclusions or scores of beings.

- knowledge_factor: 0.80; higher indicates greater confidence in protocol organization, not case-specific legal certainty.
- eco_impact_value: 0.50; higher is preferable; deployment impacts remain unmeasured.
- harm_risk: 0.25; lower is preferable; reflects unresolved legal interpretation, not a personal-risk estimate.
- accessibility_impact: 0.90; higher indicates stronger intended accessibility.
- rights_alignment: 0.95; higher indicates stronger intended alignment with EqualNet protections.

Attribution: PPX1-4343-B3F538849F23B31D-4115 — document credit and configured workstream metadata only. Attribution does not establish biological binding, verified identity, consent, capability authorization, execution evidence, or authority over another person or system.
