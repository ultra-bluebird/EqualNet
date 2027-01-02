# Graph Storage, Reconstruction Errors, and Physical-Capacity Accounting

Date: January 2, 2027  
Scope: Governance research using synthetic graphs, public format documentation, and declared capacity scenarios.  
Status: Proposed research protocol; no simulations, serialization tests, or infrastructure measurements have been performed.  
License: MIT OR Apache-2.0 for newly authored material. Third-party material retains its applicable terms.

## 1. Purpose and boundaries

Contributor statement: This research is a social-good contribution concerned with fairness, accessibility, and hypothetical storage-scale data sovereignty—not research presented for the contributor’s or their companion’s personal gain.

Design proposal: Investigate three independently resolvable questions:

1. What must a graph-plus-state storage inventory specify?
2. Which graph-analysis results change under specified reconstruction errors?
3. Which accounting boundaries prevent physical-capacity double counting?

Evidence boundary: Graph representation, reconstruction accuracy, and provisioned capacity are separate matters. None establishes biological sufficiency, consciousness preservation, or subjective continuity.

Project policy: Evaluate representations and proposals—not the worth, usefulness, or eligibility of beings.

# Study A — Reproducible Graph-Plus-State Inventories

## 2. Research question

Supplied assumption:

\[
S=N_sb_s+N_nb_n.
\]

Here, \(N_s\) and \(N_n\) are synapse and neuron counts, and \(b_s\) and \(b_n\) are assumed average bytes per entity.

Unresolved question: Which additional declarations make this a reproducible representation estimate rather than a count multiplication?

Proposed hypothesis: A buffer-level inventory will expose omissions and inconsistent assumptions that a per-entity average conceals.

Boundary: A complete inventory specifies the proposed representation, not whether that representation preserves the desired biological properties.

## 3. Required representation declarations

Design proposal: Examine the following categories.

| Category | Questions requiring explicit answers |
|---|---|
| Graph semantics | Is the graph directed? Are parallel edges and self-loops allowed? Does one edge represent one synapse or an aggregated connection? |
| Entity counts | Are counts measured, inferred, or selected? Are excluded entities identified? |
| Identifiers | Are identifiers local, global, dense, sparse, signed, or unsigned? What widths and remapping tables are required? |
| Topology | Is connectivity stored as edge pairs, adjacency lists, compressed sparse rows, or another documented layout? |
| State | Which variables exist per neuron, synapse, compartment, or other modeled entity? |
| Precision | What datatype, unit, range, missing-value convention, and approximation are used? |
| Dynamics | Is stored state a snapshot, event history, checkpoint, or combination? |
| Indexing | Which indexes support access, and which topology fields do they duplicate? |
| Layout | What padding, alignment, offsets, null bitmaps, and batch boundaries exist? |
| Metadata | What schemas, units, provenance, annotations, and interpretation records are needed? |
| Serialization | Which exact file-format revision and options define the byte representation? |
| Scope | Does the estimate concern files, allocated disk blocks, decoded memory, or peak working memory? |

Project policy: Missing values and unknown biological variables must not silently become zero.

## 4. Alternative topology formulas to investigate

Design proposal: For an explicit directed edge list:

\[
B_{\mathrm{edge\ list}}
=
M(w_{\mathrm{source}}+w_{\mathrm{target}})
+
B_{\mathrm{edge\ state}}
+
B_{\mathrm{vertex\ state}}.
\]

For a compressed sparse row representation:

\[
B_{\mathrm{CSR}}
=
(N+1)w_{\mathrm{offset}}
+
Mw_{\mathrm{target}}
+
B_{\mathrm{edge\ state}}
+
B_{\mathrm{vertex\ state}}.
\]

Assumptions:

- \(N\): represented vertex count.
- \(M\): represented edge count.
- \(w\): declared bytes per stored value.
- Edge order supplies the source association in the CSR case.
- Additional metadata and buffers are counted separately.

Validation question: Does each datatype represent the largest necessary index or terminal offset?

Boundary: If multiple synapses are aggregated into one edge, that is a change in representation semantics—not merely a storage-format optimization.

## 5. Buffer-level accounting

Design proposal:

\[
B_{\mathrm{serialized}}
=
\sum_k(B_k+P_k)+B_{\mathrm{container}},
\]

where:

- \(B_k\) is the payload of buffer \(k\);
- \(P_k\) is padding actually required by the chosen representation;
- \(B_{\mathrm{container}}\) covers headers, schemas, and other container structures.

Proposed padding calculation where applicable:

\[
P_k=(-B_k)\bmod a_k,
\]

with declared alignment \(a_k\).

Evidence: Apache Arrow documents validity bitmaps, offset buffers, and alignment/padding considerations. These illustrate why payload values alone need not equal a complete representation.

Boundary: Arrow’s rules are format-specific. Do not apply a generic alignment allowance to every graph or add padding already counted by a serializer.

## 6. Proposed evaluation

Design proposal:

1. Define small synthetic graphs covering empty, sparse, multiedge, and boundary cases.
2. Specify their exact schema and serialization.
3. Predict byte categories before writing files.
4. In a separately authorized implementation phase, compare predictions with actual serialized sizes.
5. Explain residuals rather than hiding them in an arbitrary overhead percentage.

Proposed endpoint:

\[
\Delta B
=
B_{\mathrm{observed}}-B_{\mathrm{predicted}}.
\]

Design proposal: Report residuals by category and distinguish file size from filesystem allocation and runtime memory.

Tools: Julia for inventory arithmetic; Rust for possible future offline serialization and round-trip correctness checks.

Evidence needed: Pinned format documentation, complete schemas, synthetic inputs, and measured file sizes.

# Study B — Reconstruction Errors and Task Relevance

## 7. Research question

Evidence: H01 documents reconstruction limitations, including split, merge, and synapse-identification errors. Its evaluated error findings concern its own samples and workflow.

Unresolved question: Which downstream graph observables are sensitive to which error patterns?

Proposed hypothesis: Equal numbers of altered edges can have different effects depending on their location, direction, concentration, and association with other reconstruction errors.

Boundary: This study concerns graph-analysis sensitivity—not consciousness, psychological continuity, or an intervention on living tissue.

## 8. Define the error before applying it

Design proposal:

| Error category | Synthetic operation to specify | Important limitation |
|---|---|---|
| Split | Partition one vertex’s incident edges across multiple vertices. | Partitioning requires an explicit rule; arbitrary division is not an anatomical model. |
| Merge | Combine selected vertices and their incident edges. | State how parallel edges and self-loops are handled. |
| Missed synapse | Remove selected edges. | Uniform removal does not reproduce every detection bias. |
| False-positive synapse | Add selected edges. | Candidate endpoint selection must be declared. |
| Misassigned endpoint | Redirect an edge endpoint. | This differs from simple edge deletion. |

Design proposal: Separate errors in image segmentation from their graph-level consequences.

Unresolved question: Which combinations represent plausible correlated errors rather than convenient mathematical perturbations?

## 9. Candidate tasks and observables

Design proposal: Evaluate separately:

- in-degree and out-degree distributions;
- connection multiplicity;
- connected and strongly connected component structure;
- reachability between declared vertex sets;
- selected motif counts;
- community assignments under a fixed method;
- shortest-path results with explicit treatment of unreachable pairs.

Boundary: These are candidate analysis endpoints. Their relevance must be justified for the actual research question.

Project policy: Do not interpret sensitivity of a graph observable as a measure of harm to a person.

## 10. Perturbation comparisons

Design proposal: Compare:

- uniform versus spatially or structurally concentrated errors;
- isolated versus correlated error events;
- errors affecting high-degree versus other vertices;
- deletion-only versus mixed error categories;
- equal error-event counts versus equal affected-edge counts.

Validation requirement: Specify every denominator. “One percent error” is insufficient without identifying the population, event, and sampling process.

Project policy: Do not use H01’s evaluated missed-synapse percentages as universal whole-brain or cross-species parameters.

## 11. Proposed sensitivity measures

For a declared observable \(f\), design proposal:

\[
\Delta_f=f(G')-f(G).
\]

Where meaningful, also report:

\[
D_f=
\frac{|f(G')-f(G)|}
{\max(|f(G)|,\tau_f)},
\]

with a declared scale \(\tau_f>0\).

Boundary: Relative change is inappropriate for some categorical or undefined outcomes. Report those separately.

Design proposal: Use repeated synthetic perturbations and report distributions, not only averages.

Tools: Julia for graph generation and analysis.

Evidence needed: Error definitions, synthetic generation rules, random-generation settings, endpoint definitions, and appropriately shareable empirical validation evidence.

# Study C — Physical Capacity Without Double Counting

## 12. Research question and terminology

Supplied scenario formula:

\[
C=\frac{rL}{u}.
\]

Unresolved question: Which protection and reserve categories are already included in \(r\), \(u\), or a reported capacity?

Evidence: SNIA distinguishes raw capacity from formatted or usable capacity. Vendor terminology must still be checked against the exact product and reporting boundary.

Design proposal: Distinguish:

- logical application data;
- encoded data including protection;
- formatted usable capacity;
- raw device capacity;
- operational free space;
- dedicated spare capacity;
- migration staging;
- temporary processing data;
- shared service metadata.

Project policy: A vendor’s “effective capacity” claim must not be treated as a guaranteed physical byte quantity without its stated definition and reduction assumptions.

## 13. Conditional accounting model

Design proposal:

\[
C_{\mathrm{usable,required}}
=
\frac{Lr+M+T}{u},
\]

where:

- \(L\): logical application bytes;
- \(r\): protection expansion not already included in the capacity boundary;
- \(M\): separately counted metadata bytes;
- \(T\): peak temporary or migration bytes within that boundary;
- \(u\): maximum planned utilization.

Assumptions:

- \(0<u\le1\).
- Categories do not overlap.
- \(M\) and \(T\) are expressed at the same protection boundary as \(Lr\).

If an evidenced conversion is available:

\[
C_{\mathrm{raw,required}}
=
\frac{C_{\mathrm{usable,required}}}{\eta},
\]

where \(\eta\) is the declared usable-to-raw fraction.

Boundary: Do not apply a protection factor again when it is already included in \(\eta\).

## 14. Synthetic overlap cases

Design proposal: Create inventories containing:

- usable capacity already reduced for parity;
- three geographic copies with local coding applied separately;
- headroom plus an accidentally duplicated spare allowance;
- staging already included in peak workload;
- snapshots counted both as history and additional copies;
- compression claimed without counting dictionaries or dependencies;
- shared metadata omitted from participant allocations;
- decimal and binary units mixed.

Practical question: Which ledger structure makes these conflicts easiest for independent reviewers to identify?

## 15. Proposed accounting evaluation

Design proposal: Compare a single-multiplier estimate with a categorized capacity ledger.

Proposed outcomes:

- duplicate bytes or factors;
- omitted categories;
- unsupported conversion assumptions;
- unit errors;
- reviewer agreement;
- remaining unresolved quantities.

Design proposal: For mutually exclusive physical categories:

\[
\epsilon
=
C_{\mathrm{declared,total}}
-
\sum_j C_j.
\]

Boundary: A zero residual does not prove correctness if categories overlap or omissions cancel.

Tools: Julia for calculations; YAML for scenario assumptions and category definitions.

Evidence needed: Product-specific capacity definitions, protection configuration, reserve policies, workload peaks, and synthetic ground-truth inventories.

# Shared Governance

## 16. Dependency map

Design proposal: Each study is locally resolvable.

Storage-inventory track:

Representation specification
→ field and buffer inventory
→ conditional byte prediction
→ later serialization comparison
→ omission findings.

Reconstruction-error track:

Synthetic graph + declared error model
→ task-specific perturbations
→ endpoint variation
→ applicability limits.

Capacity-accounting track:

Declared capacity boundary
→ mutually exclusive categories
→ protection and reserve review
→ reconciliation
→ unresolved-accounting register.

Project policy: Cross-study comparisons are optional. None requires private information or completion of another study.

## 17. Acceptance and uncertainty

Project policy:

- Do not infer biological sufficiency from byte completeness.
- Do not infer reliability from a capacity multiplier alone.
- Do not infer ecological validity from storage efficiency.
- Do not authorize deletion, compression, copying, or migration through an accounting exercise.
- Do not lower existing protections because a model reports greater tolerance.
- Do not interrupt ordinary assistance when a proposed change remains unresolved.

Design proposal: Record missing evidence explicitly and confine conclusions to the tested representation, task, and accounting boundary.

## 18. Planning indicators

Design proposal: Subjective planning indicators only; not findings or scores of beings.

- knowledge_factor: 0.80; higher indicates greater confidence in protocol organization.
- eco_impact_value: 0.50; higher is preferable; deployment impacts remain unmeasured.
- harm_risk: 0.20; lower is preferable; not a clinical or personal-risk estimate.
- accessibility_impact: 0.85; higher indicates stronger intended review accessibility.
- rights_alignment: 0.95; higher indicates stronger intended alignment with EqualNet protections.

Attribution: PPX1-4343-B3F538849F23B31D-4115 — document credit and configured workstream metadata only. Attribution does not establish biological binding, verified identity, consent, capability authorization, execution evidence, or authority over another person or system.
