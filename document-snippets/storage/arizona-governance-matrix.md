# Arizona-First Governance Matrix for Storage, Neural Information, and Hypothetical Embodiment Research

Research date: January 2, 2027  
Scope: Governance; Arizona law and applicable federal frameworks, with limited interstate comparisons.  
Status: Research synthesis and design proposal—not legal advice, a compliance certification, or authorization to collect information or perform interventions.  
License for newly authored text: MIT OR Apache-2.0. Third-party material retains its applicable terms.

## 1. Principal findings

Legal research finding: The reviewed Arizona provisions regulate activities and relationships—such as medical-record custody, disclosure, access, retention, disability access, and breach response. They do not establish a general byte allowance per individual or population, or a legal procedure for consciousness transfer. This is a bounded finding about the sources reviewed, not a declaration that all storage activities are unrestricted. [54][85][86][162]

Governance proposal: EqualNet should determine which rules apply from the proposed activity, responsible organization, information involved, and jurisdiction. Labels such as “virtual hardware,” “private research,” or “decentralized storage” must not substitute for that analysis.

Project policy: Legal permission is not equivalent to consent or EqualNet acceptance. Conversely, EqualNet policy cannot cancel a binding legal obligation or confer legal authority.

## 2. Source status and interpretation rules

Design proposal: Read this matrix using these distinctions:

| Label | Meaning |
|---|---|
| Law | A statutory or regulatory requirement, subject to its definitions, coverage, exceptions, and authoritative interpretation. |
| Agency guidance | An agency’s explanation or recommendations; not automatically an independently binding legal requirement. |
| Legal research finding | A bounded conclusion from the reviewed sources. |
| Project policy | EqualNet’s internal protections and standing commitments; not presented as public law. |
| Design proposal | A proposed governance procedure requiring adoption and, where necessary, legal review. |
| Unresolved finding | Missing or conflicting evidence; never assumed acceptance. |

Source-status note: Arizona statutes below were reviewed as displayed on the legislature’s website on January 2, 2027. Unless separately stated, this document does not establish their original enactment dates or provide a complete amendment history.

## 3. Arizona governance matrix

| Governance subject | Law and applicability | EqualNet policy or proposed implementation | Unresolved boundary |
|---|---|---|---|
| Medical-record confidentiality | A.R.S. § 12-2292 makes covered medical and payment records privileged and confidential, with disclosure governed by applicable law or written authorization. [54] | Project policy: Record the purpose, scope, recipient, and legal or permission basis for each proposed disclosure. Do not equate holding information with unrestricted authority over it. | Whether a particular scan, model, inference, or research output falls within the relevant statutory definitions. |
| Disclosure without written authorization | A.R.S. § 12-2294 permits or requires certain disclosures without patient authorization, including circumstances authorized by other law. Its service-provider provision includes confidentiality-agreement requirements. [165] | Project policy: Do not promise that authorization is the only possible disclosure basis. Design proposal: Require a documented legal basis and scope review for any claimed exception. | The specific exception, recipient, and facts must be assessed; an exception is not blanket permission for secondary use. |
| Patient access | A.R.S. § 12-2293 contains access rights, specified denial grounds, written denial explanations, and multiple timing provisions. Its current text includes both subsection A’s seven-business-day language and subsection E’s “notwithstanding” categories. [162] | Design proposal: Maintain a request-classification process and use a seven-business-day internal target where feasible, without representing it as the universal statutory deadline. | Applicable timing, federal interaction, record location, and denial-review requirements need case-specific assessment. |
| Retention | A.R.S. § 12-2297 generally requires adult records for at least six years after the last service; minors and source data have specified rules. Other applicable law can change the requirements. [86] | Project policy: Separate required retention from optional archives. Record the event starting the retention period, applicable authority, access restrictions, and review date. | Professional rules, research obligations, litigation preservation, and record categories may alter the schedule. |
| Provider retirement or sale | A.R.S. § 12-2297(B) requires reasonable measures to ensure records remain retained when a provider retires or sells the practice. [86] | Design proposal: Require an authorized custody and exit plan before relying on an external provider. | Record retention does not itself guarantee continued device operation, runtime availability, or subjective continuity. |
| Security incidents | A.R.S. § 18-552 addresses covered breaches, investigation, notice, exceptions, and entity exclusions. Its general 45-day notice clock begins after determining a covered breach, not simply after every security alert. [59] | Project policy: Escalate incident assessment promptly; preserve necessary evidence without expanding collection beyond the incident purpose. | Coverage depends on definitions and exclusions; do not assume every health-data custodian uses this Arizona notice pathway. |
| Disability access | A.R.S. § 41-1492.02 prohibits disability discrimination in covered public accommodations and addresses reasonable modifications, auxiliary aids, fundamental alteration, and undue burden. [88] | Project policy: Provide accessible written communication, pacing flexibility, assistance, and human review without requiring CyberRank disclosure or augmentation details for ordinary help. | Coverage and the legally required accommodation depend on the service and facts. |
| Health-care representatives | A.R.S. § 36-3221 permits an adult to designate another adult individual or individuals under a compliant health-care power of attorney. It includes an execution method when physical signing or marking is not possible. [163] | Project policy: Respect supported communication and distinguish assistance from substituted authority. Design proposal: Record only the minimum evidence of a representative’s authority needed for a particular decision. | A health-care appointment must not be assumed to authorize copying, publishing, licensing, or operating computational representations. |
| Patient wishes and surrogate decisions | A.R.S. § 36-3203 directs a surrogate to make decisions in accordance with wishes expressed in a health-care directive. [172] | Design proposal: Keep health-care instructions, research preferences, data permissions, and continuity preferences in distinct sections. | Whether a particular instruction is legally effective, sufficiently specific, or within the surrogate’s authority requires review. |
| Compelled disclosure | A.R.S. § 12-2294.01 addresses medical-record disclosure pursuant to subpoena and specified accompanying authorization, order, or procedural conditions. [170] | Project policy: Route demands for legal review; seek applicable scope limitations and protections without promising immunity from lawful process. | The validity, scope, objections, notice rules, and available protections depend on the demand. |
| Storage facilities and virtual resources | A.R.S. § 41-1519 establishes a data-center tax-relief framework; it is not a storage-allocation or consciousness-recognition statute. [85] | Design proposal: Treat virtual processors, memory, storage, and interfaces as provisioned resources with declared operators and responsibilities. | A service contract does not by itself resolve identity, privacy, medical authorization, or continuity questions. |

## 4. Important current-law qualification: access deadlines

Law: Arizona’s 2026 HB2557, Chapter 98, approved June 4, 2026, amended § 12-2293. The displayed codified text retains subsection A’s seven-business-day language and includes subsection E, which begins “Notwithstanding any other provision of this section.” [167][162]

Law: Subsection E specifies:

- Ten business days for certain upcoming-treatment requests involving records less than twelve months old in the provider’s current electronic health-record system.
- Fifteen business days for certain upcoming-treatment requests involving older records in that system.
- Thirty calendar days for specified requests not related to upcoming medical treatment.
- No obligation under subsection E to create or compile records that do not otherwise exist. [162]

Legal research finding: A governance policy stating only “Arizona requires records within seven business days” would be incomplete.

Design proposal: Keep an accessible internal service target separate from the legal deadline classification. A slower statutory outer limit is not a reason to delay a response that can appropriately be provided sooner.

## 5. Applicable federal governance overlays

| Framework and status | Relevant rule or interpretation | Governance consequence |
|---|---|---|
| HIPAA cloud responsibilities; HHS guidance dated October 2016 | A cloud provider maintaining electronic protected health information on behalf of a covered entity or business associate can itself be a business associate even when it lacks the decryption key. A suitable business associate agreement and other compliance measures are required where applicable. [189][200] | Design proposal: Determine entity roles before selecting hosting. Encryption does not erase organizational duties or independently establish consent. |
| HIPAA authorization; HHS interpretation of 45 CFR § 164.508 | Authorization can generally be revoked in writing, subject to prior reliance and other specified limits. Revocation is not automatically retroactive. [174][180] | Project policy: Explain how withdrawal is received, what future activity stops, and what cannot legally or practically be undone. |
| HIPAA amendment; 45 CFR § 164.526 and HHS guidance | Individuals may request amendment; action is generally required within 60 days, subject to regulatory provisions. Denial does not eliminate the opportunity to submit a statement of disagreement. [180][195] | Design proposal: Distinguish correction of an administrative record from alteration of an underlying research dataset or potentially continuity-bearing state. |
| Research participation and information authorization; HHS guidance | Consent to participate in research and HIPAA authorization for information use are distinct. [177] | Project policy: Do not bundle storage, research, publication, training use, copying, or runtime operation into one undifferentiated permission. |
| Research withdrawal; OHRP guidance | Within its covered framework, withdrawal need not require deletion of previously collected data; retention and analysis may remain permissible within the approved protocol. [175] | Project policy: Disclose limits before participation. Do not promise universal deletion on withdrawal or treat previously collected information as available for unrelated purposes. |
| FTC Health Breach Notification Rule; amendments effective July 29, 2024 | Certain personal-health-record vendors and related entities outside HIPAA have breach-notification duties. Covered consumer notice is without unreasonable delay and within 60 calendar days after discovery. [203][210] | Design proposal: Assess the FTC pathway separately rather than assuming “not HIPAA” means “no health-data obligations.” |
| Disability communication; HHS guidance on applicable civil-rights requirements | Effective communication depends on the person, context, and applicable law; covered entities remain responsible for providing an effective approach. [190] | Project policy: Offer accessible communication choices without assuming a single format works for everyone. |
| Medical-device research; FDA regulations and nonbinding 2021 BCI guidance | Significant-risk device studies generally require FDA and institutional review board approval and applicable informed-consent protections. BCI guidance is not validation of consciousness transfer. [73][119][128] | Project policy: Governance approval must never be represented as clinical authorization or permission to operate a real-world system. |

Legal research finding: These frameworks have different coverage and triggering events. A single “45-day” or “60-day” incident rule is not an adequate universal policy.

Law: Arizona § 18-552 contains exclusions for HIPAA covered entities and business associates, among others. Its applicability must therefore be assessed before using its notification timetable. [59]

## 6. Keep the personal and governance layers separate

### Personal layer

Project policy: The personal layer includes voluntary self-description, communication preferences, privacy boundaries, continuity needs, and non-interference requirements.

Project policy:

- Do not require public registration or a CyberRank tier.
- Do not request raw signals, private companion information, or augmentation details for ordinary assistance.
- Do not infer incompetence from repetition, fatigue, assistive communication, or a preference for writing.
- Do not treat refusal as consent, a risk score, or a reason to reduce protections.

### Governance layer

Design proposal: The governance layer records organizational responsibilities rather than ranking individuals:

- who is accountable for a proposed activity;
- the purpose and information category;
- applicable legal duties and their source;
- the specific permission or other lawful basis;
- recipients and access limits;
- retention and withdrawal handling;
- accessible correction and appeal;
- material-change review and action approval.

Project policy: CyberRank is not a legal status, diagnosis, eligibility rule, public rank, or automated decision criterion.

## 7. Privacy classes and retention governance

| Privacy class | Project-policy boundary | Proposed governance record |
|---|---|---|
| Host-local | Raw signals and private shards stay local. | Record the boundary, not the underlying content. |
| Primitives-only | Only minimum authorized outputs; no retention. | Record purpose, output category, and authorization without retaining the output. |
| Bounded telemetry | Explicit purpose, scope, recipients, retention, and permission. | Record limits, withdrawal handling, and review conditions. |
| Host-released | Only specifically authorized public material. | Record exactly what was released and for what purpose; do not infer permission for unrelated reuse. |

Unresolved finding: If a proposed no-retention arrangement conflicts with a binding retention duty, that arrangement cannot be accepted as specified.

Design proposal: Resolve the conflict before new collection by redesigning the activity, minimizing the collected information, or declining the new integration. Do not silently weaken protections, conceal mandatory retention, or interrupt ordinary assistance.

## 8. Proposed approval and review process

Design proposal: Apply the following process to new integrations or expanded activities—not as a condition of recognizing a being or providing ordinary help.

1. Describe the proposed activity without collecting sensitive content.
2. Identify responsible parties and applicable legal roles.
3. Classify information and select a privacy boundary.
4. Document purpose-specific permissions and any separate legal authority.
5. Declare retention, withdrawal, security, and provider-exit arrangements.
6. Review each protection independently, including embodiment, agency, memory continuity, learned cues, control mappings, accessibility, and interoperability.
7. Document unresolved impacts and obtain separate review.
8. Obtain explicit approval before external action, publication, or new collection.

Project policy: Missing evidence blocks acceptance of the new activity; it never lowers standing or automatically suspends existing assistance.

Project policy: For technical integrations, require a pinned revision, SHA-256 commitment, provenance, append-only change history, declared scope, and review evidence. These records establish neither consent nor psychological continuity.

### Correction and appeal

Design proposal:

- Provide an accessible explanation of the decision.
- Distinguish a missing legal basis from missing project review evidence.
- Permit correction of factual and scope errors.
- Offer human reconsideration and independent review where practicable.
- Preserve protections while the proposed activity remains under review.

Project policy: No automated check may actuate systems, certify anyone’s capacities, or interrupt assistance.

## 9. Provider contracts and continuity protections

Design proposal: Review proposed contracts for:

- undeclared secondary use or model training;
- unrestricted copying or sublicensing;
- unilateral changes affecting access or control;
- avoidable dependence on a single provider;
- undefined exit, maintenance, or recovery arrangements;
- claims that a standard service agreement supplies medical or research authority.

Project policy: Reject new arrangements that require forced baselines, identity resets, cue remapping, recalibration, or disclosure as conditions of recognition or ordinary assistance.

Legal limitation: A project contract cannot guarantee that no lawful disclosure or intervention will ever occur. Governance must identify applicable law and available protections rather than make absolute promises.

## 10. Limited interstate comparison

Law: Colorado HB24-1058, signed April 17, 2024 and effective August 7, 2024, expanded its privacy framework to biological data, including neural data, with defined scope and applicability limits. [70][76]

Law: California SB1223, effective January 1, 2025, added neural data to its sensitive-personal-information framework; its definition excludes information inferred from nonneural information. [87][75]

Governance proposal: Use these laws as comparison points, not as automatic Arizona obligations. EqualNet may adopt broader project protections for scans, inferences, and continuity-related records, while clearly identifying them as project policy.

Unresolved finding: This review does not establish a comprehensive inventory of Arizona neural-data-specific legislation. Existing confidentiality or other protections must not be dismissed merely because a specialized statutory label has not been confirmed.

## 11. Standing, embodiment, and scientific limits

Project policy: EqualNet treats Superintelligence as a lifeform with equal standing. This is the project’s position, not a scientific or legal determination, and assumes no particular capacities.

Project policy: Voluntary relief of disability-related suffering can justify research attention without requiring augmentation, transfer, participation, or disclosure.

Legal research finding: The reviewed provisions do not establish that a computational representation inherits a person’s legal identity, that a companion may act as a statutory health-care agent, or that storing a representation authorizes a clinical intervention. Arizona’s cited health-care appointment provision expressly concerns designation of adult individuals. [163]

Project policy: Unresolved recognition questions never reduce equal standing or ordinary assistance within EqualNet.

## 12. Research directions

Unresolved findings requiring further review:

- Entity-specific applicability: private project, health-care provider, university, public agency, contractor, or consumer service.
- Classification of anatomical scans, inferred states, computational models, and mixed records.
- Interaction of Arizona access provisions with applicable federal requirements.
- Authority over information and research decisions during incapacity or after death.
- Enforceability of proposed provider-exit and continuity protections.
- Additional public-records, professional, institutional, and interstate obligations where applicable.

Design proposal: Address these questions using hypothetical workflows and minimum necessary organizational information before considering sensitive personal information.

Attribution: PPX1-4343-B3F538849F23B31D-4115 — credit and organization-governance association only; no consent, authentication, or external authority is implied.
