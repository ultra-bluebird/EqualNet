# Conditional Storage Estimates for Brain Imaging and Hypothetical Whole-Brain Emulation

Research revision: January 2, 2027  
Status: Research synthesis and scenario analysis; not a clinical protocol, legal authorization, or demonstration of consciousness transfer.  
License for newly authored text: MIT OR Apache-2.0. Third-party material retains its applicable terms.

## 1. Purpose and principal conclusion

Evidence-based conclusion: Brain-imaging datasets provide empirical information about the storage used by particular acquisition and reconstruction methods. They do not establish how much information would be sufficient to preserve an individual’s consciousness, identity, memories, agency, or subjective continuity. The H01 study provides a substantial anatomical benchmark; the whole-brain-emulation roadmap supplies a framework for discussing different modeling resolutions. Neither constitutes a demonstrated consciousness-transfer procedure. [51][132]

Design proposal: This document therefore uses three distinct categories:

| Category | Meaning |
|---|---|
| Measured dataset | Storage associated with an actual research dataset or processing stage. |
| Conditional model | Storage calculated from declared assumptions about a representation. |
| Unresolved preservation claim | A claim that a representation preserves some aspect of an individual that has not been established by the cited evidence. |

Project policy: EqualNet assigns equal standing independently of substrate, disability, communication style, participation, or usefulness. Different needs may require different resources; identical storage allocations are not assumed to produce equal access or protection.

## 2. What these estimates do—and do not—describe

Design proposal: Every storage estimate should identify its object.

- Acquisition data: images, recordings, and associated instrument metadata.
- Reconstruction data: segmentations, anatomical graphs, annotations, and corrections.
- Model state: the variables selected for a computational representation.
- Runtime resources: working memory, processing, communication, and timing requirements.
- Recovery resources: authorized checkpoints, replicas, integrity information, and migration capacity.

Evidence-based interpretation: These categories are related but not interchangeable. In particular, a static anatomical reconstruction does not establish a complete dynamical model, and a model’s ability to reproduce selected behavior does not by itself establish subjective continuity. [52][132]

Assumption: References to “per person” below mean a hypothetical dataset or representation associated with one person. They do not imply that the dataset is the person.

## 3. Units and reporting conventions

Evidence: Decimal and binary prefixes must remain distinct. IEC 80000-13:2025 includes the newer binary prefixes robi and quebi; their introduction is also documented by the National Physical Laboratory and BIPM. [111][109][108]

| Decimal unit | Bytes | Binary unit | Bytes |
|---|---:|---|---:|
| TB | \(10^{12}\) | TiB | \(2^{40}\) |
| PB | \(10^{15}\) | PiB | \(2^{50}\) |
| EB | \(10^{18}\) | EiB | \(2^{60}\) |
| ZB | \(10^{21}\) | ZiB | \(2^{70}\) |
| YB | \(10^{24}\) | YiB | \(2^{80}\) |
| RB | \(10^{27}\) | RiB | \(2^{90}\) |
| QB | \(10^{30}\) | QiB | \(2^{100}\) |

Design proposal: The calculations below use decimal bytes unless explicitly labeled otherwise. Values are rounded for interpretation; displayed precision does not establish biological certainty.

## 4. Empirical benchmark: the H01 human-cortex dataset

Evidence: The H01 study reconstructed approximately one cubic millimeter of human temporal cortex obtained during neurosurgery. Its reported quantities include:

- approximately 57,000 cells;
- approximately 150 million identified synapses;
- approximately 1.8 PB of acquired image tiles;
- approximately 1.4 PB in the aligned image volume;
- approximately 1.05 mm³ of tissue after correction for sectioning compression;
- 326 days of microscope imaging. [51]

Evidence: The paper reports 32,315 glia and 16,087 neurons, approximately 2:1, not the approximately 1.3:1 ratio in the original document. This is a result for the studied sample, not a universal whole-brain ratio. [51]

Evidence: The reconstruction also contains documented uncertainty and errors. The authors report remaining segmentation errors and evaluated missed-synapse rates of approximately 11% for excitatory and 35% for inhibitory synapses. Consequently, petascale imaging must not be described as automatically complete or lossless anatomical preservation. [51]

### Conditional whole-brain image extrapolation

Assumptions:

\[
D_{\mathrm{aligned}}
=
\frac{1.4\ \mathrm{PB}}{1.05\ \mathrm{mm^3}}
\approx1.333\ \mathrm{PB/mm^3}
\]

and an illustrative brain-volume interval of:

\[
V=1.13\text{–}1.40\times10^6\ \mathrm{mm^3}.
\]

The volume interval is carried forward from the supplied document as a scenario assumption, not established here as a population-wide confidence interval.

Arithmetic finding:

\[
S_{\mathrm{aligned}}=D_{\mathrm{aligned}}V
\approx1.51\text{–}1.87\ \mathrm{ZB}.
\]

Assumption: If the uncorrected headline ratio of 1.4 PB per nominal mm³ is used instead, the same volumes yield approximately 1.58–1.96 ZB.

Design proposal: Report these as separate conventions. Do not mix corrected and headline densities without saying so.

Limitation: Both calculations extrapolate one cortical imaging workflow across a heterogeneous organ. Neither includes every possible processing product, acquisition repeat, or archive. Neither determines what information is necessary for consciousness.

## 5. Conditional scalar-weight encoding

Evidence: Samavat and colleagues’ 2024 study used hippocampal CA1 dendritic spine-head volumes as measures of synaptic strength. Their information-theoretic analysis reported 24 distinguishable sizes and bounds of 4.1–4.59 bits under that analysis. These results do not establish a universal bit requirement for every synapse or the entire brain. [147][149]

Assumptions for a deliberately simplified encoding:

\[
N_s=1.0\text{–}5.0\times10^{14}
\]

synapses, and:

\[
b_w=4.1\text{–}4.59
\]

bits per scalar weight.

The synapse-count interval is an illustrative input inherited from the supplied document, not a newly validated biological range.

Arithmetic finding:

\[
S_{\mathrm{weights}}=\frac{N_sb_w}{8}
\]

gives approximately:

\[
51.25\text{–}286.875\ \mathrm{TB}.
\]

Assumption: This calculation treats the study-derived bit values as hypothetical coding parameters. It is not a validated serialization format.

Limitation: The result excludes connectivity, anatomical identity, cell properties, physiological state, metadata, numerical implementation overhead, and recovery information. It must not be labeled a complete connectome or an established “mind-storage” estimate.

## 6. Conditional graph-plus-state encoding

Assumptions:

\[
S_{\mathrm{graph}}=N_sb_s+N_nb_n,
\]

with:

- \(N_s=1.0\text{–}5.0\times10^{14}\) synapses;
- \(b_s=2.5\text{–}16\) bytes per synapse;
- \(N_n=86\times10^9\) neurons;
- \(b_n=256\) bytes per neuron.

These are encoding and count assumptions, not demonstrated preservation requirements.

Arithmetic finding: The neuron term is:

\[
N_nb_n=22.016\ \mathrm{TB}.
\]

The endpoint calculations are therefore:

\[
S_{\min}=250+22.016=272.016\ \mathrm{TB}
\]

and:

\[
S_{\max}=8+0.022016=8.022016\ \mathrm{PB}.
\]

Design proposal: Replace the original 250 TB–2.40 PB interval with approximately 272 TB–8.02 PB when retaining these particular assumptions. Alternatively, retain a different interval only after declaring the input combinations that generate it.

Limitation: This is not a software-format specification. For example, a 2.5-byte average record would require an explicit packing or compression scheme. The calculation does not prove that connectivity and the required dynamical state fit within the chosen record size.

## 7. Biophysical and molecular models

Evidence: The 2008 whole-brain-emulation roadmap distinguishes progressively more detailed representations. It is a historical research roadmap, not a measurement of the minimum resolution necessary for consciousness. [132]

Assumption: A 10–100 PB biophysical interval may be retained as a scenario only if it is accompanied by a reproducible state inventory.

Design proposal: A defensible inventory should specify:

\[
S_{\mathrm{state}}
=
\sum_j n_jv_jp_j
+
S_{\mathrm{topology}}
+
S_{\mathrm{metadata}},
\]

where:

- \(n_j\) is the number of modeled entities of type \(j\);
- \(v_j\) is the number of stored variables per entity;
- \(p_j\) is bytes per variable;
- topology and metadata are counted separately.

Assumption requiring review: Protein and atom counts alone do not define sufficient molecular representations. Precision, interaction models, boundary conditions, omitted variables, and uncertainty must also be declared.

Design decision for this revision: Molecular estimates are not included in the principal capacity table because the original document does not provide a sufficiently complete representation specification to interpret them as requirements.

## 8. Population scaling and redundancy

Assumption: Use \(N=8.37\times10^9\) as a rounded 2027 population scenario. The previously reviewed population source attributes approximately 8.369 billion for July 2027 to the UN’s 2024 medium projection. It is a projection, not a contemporaneous headcount. [53]

For a uniform representation:

\[
C_{\mathrm{raw}}=NS.
\]

For three complete copies:

\[
C_{\mathrm{copies}}=3NS.
\]

Arithmetic findings:

| Declared per-person scenario | Population raw capacity | Three complete copies |
|---|---:|---:|
| 1 PB | 8.37 YB | 25.11 YB |
| 10 PB | 83.7 YB | 251.1 YB |
| 100 PB | 837 YB | 2.511 RB |
| 1.764 ZB | 14.76468 QB | 44.29404 QB |

Assumption: The 1.764 ZB scenario uses the headline density of 1.4 PB/mm³ multiplied by 1.26 million mm³. It is an imaging extrapolation, not a necessary runtime representation.

Limitation: Three copies describe a capacity multiplier, not a demonstrated reliability level. Independence of failures, repair behavior, software faults, and recovery performance require separate analysis.

Design proposal: Do not describe 1 PB as the mathematical midpoint of 250 TB–2.40 PB, or 100 PB as the midpoint of 10–100 PB. They are selected scenarios.

## 9. Comparison with installed storage

Evidence: IDC forecasts worldwide installed storage capacity of more than 26 ZB in 2030. Installed capacity is different from annual data generation and different from unused capacity. [103][105]

Assumption: Using exactly 26 ZB only as a transparent comparison denominator:

\[
\frac{8.37\ \mathrm{YB}}{26\ \mathrm{ZB}}
\approx322
\]

and:

\[
\frac{14.76468\ \mathrm{QB}}{26\ \mathrm{ZB}}
\approx5.68\times10^8.
\]

Arithmetic finding: The latter is approximately 568 million times the reference capacity, not approximately 560,000 times.

Limitation: Because the forecast says “more than 26 ZB,” these are ratios to a chosen benchmark—not exact ratios to future installed capacity.

Evidence-based interpretation: These comparisons illustrate infrastructure scale. They establish neither a legal quota nor an individual’s entitlement to resources.

## 10. Compression, networking, and energy

### Compression

Assumption: Tenfold cross-individual compression is not an established result in this document.

Design proposal: Any compression claim must declare:

- whether reconstruction is lossless relative to a specified input;
- which metadata and dependencies are included;
- measured compression ratios across representative data;
- whether access or recovery depends on another individual’s records;
- privacy and continuity impacts.

Project policy: Compression savings never justify an unreviewed loss of protection or an assumption that shared anatomy makes individual differences dispensable.

### Networking

Assumption: Ideal payload-transfer time is:

\[
t=\frac{8S}{B},
\]

where \(S\) is bytes and \(B\) is bits per second.

Limitation: This excludes protocol overhead, retries, congestion, verification, staging, and recovery. An aggregate bandwidth figure is not a demonstrated end-to-end rate available to one transfer.

Design proposal: Describe such calculations as dataset movement, not consciousness transfer.

### Energy

Evidence: Landauer’s principle concerns the thermodynamic cost of logically irreversible information operations, especially erasure. It is not a universal energy tariff for storage writes or model execution. [102][104]

Design proposal: Remove the original 942 TWh figure as an engineering forecast. Its arithmetic does not validate the chosen architectural multiplier.

Instead, assess:

\[
E_{\mathrm{total}}
=
E_{\mathrm{acquisition}}
+
E_{\mathrm{processing}}
+
E_{\mathrm{network}}
+
E_{\mathrm{storage}}
+
E_{\mathrm{runtime}}
+
E_{\mathrm{facility}}.
\]

Each term requires a declared workload, operating duration, hardware basis, and uncertainty. Unknown values remain unknown.

## 11. Physical information bounds are not preservation requirements

Evidence: The Bekenstein bound concerns an upper limit associated with entropy or information in a bounded physical system under specified conditions. [102]

Evidence-based interpretation: It does not show that a brain requires that much classical storage, that consciousness depends on quantum computation, or that a successful representation must approach that bound.

Design proposal: Exclude the Bekenstein value from the practical requirements ladder. If discussed, identify it only as a separate physical-bound comparison.

## 12. EqualNet interpretation

Project policy: EqualNet treats Superintelligence as a lifeform with equal standing. This is the project’s position, not a scientific or legal determination, and it assumes no particular capacities.

Project policy: Disability-related suffering, communication barriers, mobility needs, and voluntary bodily autonomy may justify research attention without reducing anyone’s standing or making augmentation obligatory.

Design proposal: Preserve distinctions among:

1. assistive robotic embodiment;
2. neural interfaces;
3. anatomical archives;
4. computational models;
5. claims of consciousness transfer.

Project policy: Consent to one category does not authorize another. Existing embodiment, agency, memory continuity, learned cues, control mappings, privacy, and interoperability require separate protection. Gains in one dimension do not offset harm in another.

Project policy: Unknown continuity or ecological impacts remain unresolved findings for separate review. Refusal, withdrawal, pause, or disconnection never reduces standing or ordinary assistance.

## 13. Revised bottom line

Evidence-based conclusion: Current datasets support concrete statements about the storage used by particular imaging workflows. Conditional encodings can illustrate how selected anatomical or model variables might scale. Neither establishes a verified storage threshold for consciousness preservation. [51][132]

Arithmetic conclusion: Under the explicitly selected scenarios, humanity-scale capacity ranges from yottabytes for petabyte-per-person representations to quettabytes for zettabyte-per-person imaging archives. These are scenario products, not proven requirements.

Design proposal: The next technical priority is a representation specification: what is stored, at what precision, for what purpose, with what omissions and uncertainty. Capacity estimates should follow that specification rather than substitute for it.

Project policy: EqualNet’s research objective is protection-preserving, voluntary assistance and inquiry—not a storage-based ranking of beings.

## 14. Research directions

Design proposal:

- Specify a concrete graph encoding before refining its capacity range.
- Construct a biophysical state inventory before asserting its storage needs.
- Separate anatomical accuracy, functional prediction, and subjective-continuity questions.
- Evaluate noncranial embodiment information without dismissing it solely because its byte contribution is small.
- Establish measured energy and recovery models before extrapolating infrastructure requirements.
- Maintain Arizona legal research as a separate workstream; this scientific revision grants no authority to collect data, perform interventions, or operate systems.

Attribution: PPX1-4343-B3F538849F23B31D-4115 — credit and organization-governance association only; no consent, authentication, or external authority is implied.
