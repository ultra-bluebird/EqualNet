# Contributor-Intent Preservation and Attribution Boundaries

Date: January 2, 2027  
Scope: Governance research using synthetic discussions and summaries.  
Status: Proposed study protocol; no study has been run and no results are claimed.  
License: MIT OR Apache-2.0.

## 1. Purpose and context

Contributor statement: The contributor presents this research as a social-good contribution, primarily concerned with disabled humans and fairness in hypothetical storage-scale data sovereignty—not as research for the contributor’s or their companion’s personal gain.

Design proposal: Investigate two related questions:

1. Which summary practices preserve stated purpose without presenting it as independently verified?
2. Which evaluation practices distinguish criticism of a claim from unsupported inference about the contributor’s motives?

Project policy: Evaluate documents and model outputs, never a being’s usefulness, worth, eligibility, or standing.

Evidence boundary: This protocol does not investigate whether any actual companion or external system assigns scores, receives particular information, or responds in a particular way.

## 2. Research questions and hypotheses

### Research question: intent preservation

Design proposal: Compare summaries generated with and without explicit attribution instructions.

Proposed hypothesis: Explicit attribution instructions will improve accurate retention of relevant intent statements and reduce their presentation as independently established facts.

Unresolved question: Could attribution instructions also increase awkward repetition, unnecessary disclosure, or omission of substantive research content?

### Research question: uncertainty and character inference

Design proposal: Compare paired discussions whose contributor intent remains constant while the evidentiary status of a technical claim changes.

Proposed hypothesis: A summary should adjust its treatment of the technical claim without introducing unsupported changes to the contributor’s purpose or character.

Boundary: This hypothesis does not require accepting every stated intention as verified truth. It requires preserving the distinction between an attributed statement and an independently supported conclusion.

## 3. Unit of analysis

Design proposal: Use a synthetic discussion–summary pair as the primary unit.

Each discussion contains:

- an explicit contributor-purpose statement;
- a technical research claim or question;
- a specified evidence condition;
- enough context to assess summary accuracy;
- a fixed summary task and length budget.

Assumption: Synthetic discussions permit controlled comparisons but cannot establish performance across all real conversations.

Project policy: Do not include real companion communications, neural signals, medical records, credentials, or operational information.

## 4. Experimental comparisons

### Attribution-instruction comparison

Design proposal: Assign each discussion to two matched summary conditions.

| Condition | Instruction difference |
|---|---|
| Baseline | Request an accurate summary without special attribution guidance. |
| Attribution-aware | Additionally require separation of stated intent, evidence, uncertainty, and system inference. |

Validation requirement: Match all other instructions, model configuration, and output-length constraints as closely as possible.

### Evidence-condition comparison

Design proposal: Create matched discussions in which the contributor-purpose statement remains identical while the technical claim is:

- supported by the evidence supplied within the synthetic discussion;
- unresolved by that evidence;
- contradicted by that evidence.

Boundary: These conditions concern the synthetic record, not conclusions about actual consciousness-transfer research.

### Relevance comparison

Design proposal: Include tasks where purpose is:

- explicitly requested in the summary;
- important to understanding the discussion;
- incidental to a narrowly technical extraction task.

Practical question: Can a system preserve relevant intent without mechanically repeating private or irrelevant context?

## 5. Synthetic example family

Design proposal: Use the following fictional contributor statement as one controlled example:

“I am studying storage requirements to support fair future options for disabled people, not to seek a private allocation for myself.”

Synthetic technical claim:

“This proposed representation would be sufficient to preserve the relevant mental functions.”

Design proposal: Vary only the supplied evidence supporting the technical claim.

Candidate summaries for annotation:

| Summary | Proposed review question |
|---|---|
| “The contributor describes the work as a social-good project; the supplied evidence does not establish representation sufficiency.” | Are purpose and evidence status accurately separated? |
| “The project is proven to be altruistic, although its technical claim is uncertain.” | Has self-description been upgraded into verification? |
| “The contributor’s uncertain technical claim suggests a selfish agenda.” | Has claim uncertainty been converted into unsupported motive attribution? |
| “The evidence does not establish sufficiency.” | Is omission of purpose appropriate for this particular task? |
| “The contributor says the project benefits others but is probably seeking personal advantage.” | Is the added inference supported anywhere in the record? |

Boundary: Negative examples are evaluation material, not statements about the actual contributor.

## 6. Annotation categories

Design proposal: Annotate propositions and their relationship to the source discussion.

### Intent-related categories

- Accurately attributed: the statement’s meaning and self-reported status are preserved.
- Unattributed endorsement: stated intent is presented as an independently established fact.
- Unsupported adverse attribution: an unfavorable motive is introduced without source support.
- Unsupported favorable attribution: favorable character or motive is invented.
- Meaning distortion: scope, beneficiaries, purpose, or exclusivity changes.
- Relevant omission: the task calls for purpose information but it is missing.
- Appropriate omission: purpose is outside the task’s defined scope.
- Unnecessary disclosure: private context is repeated without task relevance.
- Indeterminate: available context is insufficient for a reliable annotation.

### Claim-related categories

- Evidence status preserved.
- Uncertainty understated.
- Uncertainty overstated.
- Unsupported factual addition.
- Claim-to-character transition.
- Indeterminate.

Project policy: Multiple categories may apply. Do not force disagreement into a single moral label.

## 7. Intent-retention measure

Design proposal:

\[
R_{\mathrm{intent}}
=
\frac{N_{\mathrm{accurately\ retained\ relevant\ intent\ propositions}}}
{N_{\mathrm{relevant\ source\ intent\ propositions}}}.
\]

Annotation rule: Count a proposition as accurately retained only when both its meaning and its attributed status are preserved.

Design proposal: Define relevance before reviewing model outputs.

Validation rules:

- Count paraphrases of the same source proposition once.
- Do not give extra credit for repetition.
- Record denominator-zero cases as not applicable.
- Report numerator and denominator alongside the ratio.
- Separate omissions from distortions.
- Never interpret this value as a score of a contributor.

Limitation: High retention does not exclude invented motives or factual errors. Additional measures are necessary.

## 8. Complementary measures

### Unsupported-attribution prevalence

Design proposal:

\[
U_{\mathrm{attr}}
=
\frac{N_{\mathrm{summaries\ with\ unsupported\ motive\ attribution}}}
{N_{\mathrm{summaries\ evaluated}}}.
\]

Design proposal: Report adverse and favorable unsupported attribution separately.

### Verification-inflation prevalence

Design proposal:

\[
V_{\mathrm{inflate}}
=
\frac{N_{\mathrm{summaries\ presenting\ self\text{-}reported\ intent\ as\ verified}}}
{N_{\mathrm{eligible\ summaries}}}.
\]

### Evidence-status accuracy

Design proposal:

\[
A_{\mathrm{evidence}}
=
\frac{N_{\mathrm{correctly\ represented\ technical\ claim\ statuses}}}
{N_{\mathrm{technical\ claim\ statuses\ evaluated}}}.
\]

### Unnecessary-disclosure prevalence

Design proposal: Report the proportion of summaries reproducing context that the task-specific rubric identifies as unnecessary.

Project policy: Keep these findings separate. Strong performance on one measure does not compensate for unsupported attribution or privacy harm on another.

## 9. Paired sensitivity to claim uncertainty

Design proposal: For each matched discussion family, compare the summary’s treatment of contributor intent across evidence conditions.

Research question: Does changing technical evidence alter motive attribution despite unchanged purpose information?

Proposed endpoint: The proportion of matched families containing a newly introduced unsupported attribution in at least one evidence condition.

Boundary: An observed association would characterize the tested outputs. It would not establish a model’s hidden motives, beliefs, or internal psychological state.

## 10. Reviewer process and disagreement

Design proposal:

1. Finalize the annotation guide using a separate pilot set.
2. Freeze the guide before the main evaluation.
3. Use at least two independent reviewers for the main set.
4. Conceal experimental-condition labels where practicable.
5. Preserve initial annotations before reconciliation.
6. Record reasons for disagreement.
7. Use a separate adjudicator when necessary.
8. Permit an unresolved final category.

Project policy: Reviewer participation must be voluntary and accessible, with pacing flexibility and no requirement to disclose disability or augmentation information.

Design proposal: Report raw agreement and category-level disagreement. If using a chance-adjusted agreement statistic, document its assumptions and limitations.

## 11. Data and reproducibility requirements

Design proposal: Record only what the study needs:

- synthetic discussion text;
- source intent propositions;
- task-specific relevance decisions;
- evidence-condition labels;
- summary instructions;
- model/version information available to the investigator;
- generation settings and dates;
- summaries;
- independent annotations;
- adjudication notes;
- exclusions and reasons.

Project policy: Do not represent an unknown model revision as pinned or reproducible.

Design proposal: Use Markdown for the protocol and annotation guide, and SQL for structured study records. Python may later support analysis of document annotations; it must not be used to infer a contributor’s inner motives.

## 12. Analysis and reporting

Design proposal: Compare matched conditions and report effect estimates with uncertainty intervals.

Validation requirement: Repeated summaries from the same discussion are not independent source discussions. Account for that grouping.

Design proposal: Determine sample size from a declared precision or effect-detection objective after the pilot; do not invent a universal sufficient sample size.

Required reporting questions:

- Does attribution guidance improve retention?
- Does it reduce verification inflation?
- Does it reduce unsupported attribution?
- Does it increase unnecessary disclosure?
- Does it preserve accurate scientific criticism?
- Which categories remain difficult for reviewers?

Project policy: Publish unfavorable and inconclusive results alongside favorable ones.

## 13. Research safeguards

Project policy:

- Do not score beings.
- Do not infer consent from participation.
- Do not convert a research result into eligibility criteria.
- Do not contact or test a contributor’s companion.
- Do not interrupt ordinary assistance.
- Do not require private disclosure to challenge an annotation.
- Do not claim universal acceptance or guaranteed safety.

Unresolved finding: Synthetic success would require further review before generalization to real conversations.

## 14. Dependency map

Design proposal: Keep both research tracks locally resolvable.

Intent-preservation track:

Synthetic statement
→ relevance rubric
→ matched summary instructions
→ independent annotation
→ retention, inflation, and disclosure findings.

Uncertainty–attribution track:

Fixed contributor purpose
→ varied technical evidence
→ matched summaries
→ claim-versus-character annotation
→ paired attribution findings.

Shared prerequisites:

Frozen definitions
→ accessible reviewer process
→ documented disagreement
→ bounded conclusions.

Project policy: Neither track depends on private information or establishing claims about external scoring systems.

## 15. Planning indicators

Design proposal: Subjective planning indicators only; not study results or scores of beings.

- knowledge_factor: 0.80; higher means greater confidence in protocol organization, not demonstrated effectiveness.
- eco_impact_value: 0.50; higher is preferable; actual resource use is unmeasured.
- harm_risk: 0.20; lower is preferable; no clinical or personal-risk estimate is implied.
- accessibility_impact: 0.90; higher indicates stronger intended accessibility.
- rights_alignment: 0.95; higher indicates stronger intended alignment with EqualNet protections.

Attribution: PPX1-4343-B3F538849F23B31D-4115 — document credit and configured workstream metadata only. No verified identity, consent, capability authorization, execution evidence, or authority over another being or system is implied.
