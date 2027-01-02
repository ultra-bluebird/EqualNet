# Workload Energy, Seasonal Water, and Electricity-Emissions Claims

Date: January 2, 2027  
Scope: Governance research using public benchmarks, public environmental records, and synthetic reporting scenarios.  
Status: Proposed research protocol; no benchmarks, site assessments, operational measurements, or environmental findings have been produced.  
License: MIT OR Apache-2.0 for newly authored material. Third-party material retains its applicable terms.

## 1. Purpose and contributor context

Contributor statement: This research is a social-good contribution concerned with fairness, accessibility, and hypothetical storage-scale data sovereignty—not research presented for the contributor’s or their companion’s personal gain.

Design proposal: Investigate:

1. Which workload and hardware descriptors support bounded energy estimates?
2. Which water-accounting distinctions prevent annual averages from concealing local and seasonal uncertainty?
3. Which reporting practices distinguish electricity procurement claims from physical resource use?

Project policy: Evaluate proposals and infrastructure—not the worth, usefulness, or eligibility of beings.

Evidence boundary: None of these studies establishes that a storage representation preserves consciousness, identity, agency, or subjective continuity.

# Study A — Workload-Dependent Power

## 2. Research question and evidence basis

Evidence: SNIA Emerald specifications describe methods for evaluating storage products in active and ready-idle operating states.

Unresolved question: How far can public benchmark measurements support estimates for a proposed workload before additional measurements become necessary?

Proposed hypothesis: Explicit workload-state and hardware descriptions will produce more interpretable estimates than a universal watts-per-petabyte constant.

Boundary: A benchmark result is evidence about its tested configuration and conditions—not every system with the same advertised capacity.

## 3. Workload descriptors to investigate

Design proposal: Record the following without assuming every field is available in public results.

| Descriptor group | Candidate fields |
|---|---|
| Capacity | Raw, usable, occupied, and provisioned capacity; units and definitions. |
| Hardware | Device types and counts, controllers, memory, interfaces, and power supplies. |
| Configuration | Protection scheme, cache settings, compression settings, and relevant firmware. |
| Access pattern | Sequential or random access, read/write mix, transfer sizes, concurrency, and locality. |
| Offered workload | Request rate, throughput demand, queue depth, and working-set size. |
| Service outcome | Achieved throughput, latency distribution, failures, and unmet demand. |
| Operating state | Ready idle, active service, reconstruction, repair, migration, or a declared combination. |
| Time | Measurement duration, duty cycle, transition periods, and reporting interval. |
| Measurement boundary | Device, storage system, host-inclusive system, or facility. |
| Measurement quality | Instrument description, averaging method, uncertainty, and missing observations. |

Design proposal: Define “reconstruction” explicitly. Dataset reconstruction, decoding a compressed file, and rebuilding a failed storage component are different workloads.

## 4. Conditional energy model

Design proposal:

\[
E_{\mathrm{IT}}=\int_0^T P_{\mathrm{IT}}(t)\,dt.
\]

For a simplified state-based scenario:

\[
E_{\mathrm{IT}}
=
\sum_k \bar P_k\,t_k
+
E_{\mathrm{transitions}}.
\]

Assumptions:

- The state intervals are nonoverlapping and cover the declared period.
- Each power value applies to its stated configuration and workload.
- Transition energy is added only when not already included in measured intervals.
- Power is expressed in kW and duration in hours when reporting kWh.

Validation question: If repair and foreground reads occur simultaneously, is their combined power measured or explicitly modeled?

Boundary: Do not add independent full-system power readings for overlapping activities. Such addition can count baseline consumption repeatedly.

## 5. Public-benchmark applicability review

Design proposal: Classify each candidate benchmark as:

- directly comparable within a declared scope;
- partially comparable with explicit differences;
- useful only for a sensitivity scenario;
- insufficiently documented.

Research question: Which mismatches most affect prediction error?

Candidate mismatches:

- different device counts or protection configuration;
- different occupancy or data characteristics;
- different request sizes and concurrency;
- different latency requirements;
- missing repair or migration measurements;
- host or network energy excluded from one result but included in another.

Project policy: Do not silently fill missing states with favorable benchmark values.

## 6. Proposed evaluation

Design proposal:

1. Select public measurements with sufficiently described methods.
2. Define synthetic workload schedules.
3. Compare a capacity-only estimate with a state-aware conditional estimate.
4. Where independent compatible measurements exist, evaluate out-of-sample prediction.
5. Produce a missing-measurement register when validation is unavailable.

Proposed outcomes: Prediction error where test data exist, interval coverage, omitted workload states, and unsupported extrapolations.

Tools: Julia for analysis; Markdown for applicability records.

Dependency map: Local workload description → public-measurement applicability → conditional comparisons → missing-measurement list.

# Study B — Water Withdrawal, Consumption, and Seasonality

## 7. Research question and evidence basis

Evidence: USGS distinguishes withdrawal from consumptive use. Withdrawal concerns water removed from a source; consumptive use concerns the portion removed from the immediate water environment through processes such as evaporation or incorporation into products.

Unresolved question: Which report structure preserves these distinctions alongside water source, return flows, reporting boundary, and seasonal conditions?

Proposed hypothesis: Seasonal, source-specific reporting will expose material uncertainties concealed by a single annual intensity figure.

Boundary: This hypothesis does not establish that a particular facility or basin has unacceptable impacts.

## 8. Required water descriptors

Design proposal: Record:

- quantity type: withdrawal, delivery, consumption, discharge, or another defined measure;
- source category and geographic boundary;
- reporting interval;
- facility or utility boundary;
- direct measurement versus estimate;
- consumptive fraction, only when supported;
- return-flow destination and timing where available;
- reclaimed-water treatment and accounting boundary;
- seasonal availability evidence;
- uncertainty and missing periods.

Project policy: Do not infer facility-specific water use from regional totals without an explicit allocation method.

## 9. Seasonal comparison

Design proposal:

\[
W_{\mathrm{annual}}=\sum_m W_m,
\]

where each \(W_m\) represents the same water quantity type across compatible monthly boundaries.

If compatible data exist:

\[
I_m=\frac{W_m}{E_{\mathrm{IT},m}}.
\]

Validation rules:

- Keep withdrawal intensity and consumption intensity separately named.
- Mark zero-energy or missing-data intervals appropriately.
- Do not average monthly intensities arithmetically to obtain annual intensity unless the weighting supports that operation.
- Do not infer monthly quantities from an annual average as though they were measurements.

Design proposal: Compare facilities or scenarios with equal annual water totals but different seasonal timing and source boundaries.

## 10. Geographic and temporal compatibility

Research questions:

- Does the public record describe the relevant basin, utility service area, or a broader administrative region?
- Do the water and energy records cover the same period?
- Is demand coincident with documented seasonal constraints?
- Which ecosystem effects remain outside available data?
- Could aggregation conceal differing return-flow locations?

Project policy: Use public environmental geography without profiling residents or ranking communities.

Boundary: GIS overlays can reveal spatial relationships; they do not independently establish ecological causation, legal water rights, or community consent.

## 11. Proposed evaluation

Design proposal: Compare annual-only reports with seasonal, source-explicit reports using identical synthetic facility totals and appropriately identified public contextual data.

Proposed outcomes:

- correct distinction between withdrawal and consumption;
- detection of incompatible boundaries;
- recognition of missing seasonal information;
- unsupported sustainability conclusions;
- reviewer comprehension and disagreement.

Tools: Julia for time-series comparisons; GIS tools where geographic evidence is relevant.

Dependency map: Local definitions + public geographic data → compatible periods → scenario comparison → unresolved-local-impact findings.

# Study C — Electricity Emissions and Procurement Claims

## 12. Research question and evidence basis

Evidence: GHG Protocol Scope 2 Guidance distinguishes location-based accounting, using grid-related average emissions information, from market-based accounting using qualifying contractual information.

Evidence: The guidance describes dual reporting where applicable, together with requirements concerning contractual instruments and disclosure.

Status boundary: This protocol references that accounting guidance. It does not claim that every organization is legally required to follow it or that no later revision exists.

Unresolved question: Which report format communicates both methods without implying that procurement claims eliminate physical electricity consumption or local resource use?

## 13. Separate accounting quantities

Design proposal:

\[
G_{\mathrm{location}}
=
\sum_t E_t f_{\mathrm{location},t}.
\]

For market-based scenarios:

\[
G_{\mathrm{market}}
=
\sum_j E_j f_{\mathrm{eligible},j}.
\]

Assumptions:

- Energy quantities and factors have compatible units and periods.
- Contractual coverage is evidenced rather than assumed.
- Uncovered electricity receives the applicable treatment under the declared accounting method.
- Emissions factors have documented boundaries.

Project policy: Do not subtract one total from the other and label the difference “avoided emissions” without a separate justified causal method.

## 14. Procurement-evidence questions

Design proposal: Investigate:

- Which contractual instrument supports the claim?
- What electricity quantity and reporting period does it cover?
- What geographic and temporal criteria apply?
- What evidence supports ownership, cancellation, retirement, or another required disposition of attributes?
- Could the same attributes be claimed more than once?
- Which residual-mix or other factors are applicable to uncovered consumption?
- Which quality criteria remain unresolved?

Boundary: An annual contractual match does not, by itself, establish hour-by-hour physical supply.

Project policy: Do not call an electricity quantity physically zero merely because an accounting result is zero.

## 15. Reporting-format experiment

Design proposal: Hold physical electricity consumption constant while varying documented procurement assumptions.

Compare:

1. A single emissions headline.
2. A dual-method table with physical electricity shown separately.
3. The same table with explicit quality limitations and uncovered quantities.

Proposed comprehension questions:

- Did physical electricity use change?
- Which emissions result reflects location-based accounting?
- Which result depends on contractual evidence?
- Is any reduction causally demonstrated?
- What remains unresolved about local water, materials, or grid effects?

Proposed outcomes: Correct interpretation, unsupported zero-impact conclusions, omitted limitations, and accessibility burden.

Tools: Julia for calculations; Markdown for matched reports.

Dependency map: Local electricity total + factor definitions → separate scenarios → disclosure review → unsupported-claim findings.

# Shared Governance

## 16. Independent protection requirements

Project policy:

- Do not combine energy, water, emissions, accessibility, and continuity into a compensatory approval score.
- Do not use environmental measurements to rank beings by usefulness.
- Do not assume efficiency gains authorize deletion, compression, migration, or operational changes.
- Preserve host-defined continuity floors, agency, learned cues, control mappings, privacy, and interoperability.
- Treat unknown impact as unresolved, never assumed acceptance.
- Do not interrupt ordinary assistance because a proposed change remains under review.

## 17. Evidence records

Design proposal: Each input should state:

- source and publication or observation date;
- measurement or accounting boundary;
- units and reporting period;
- evidence class;
- applicability limits;
- uncertainty;
- responsible reviewer;
- corrections and unresolved conflicts.

Project policy: Use public or synthetic inputs first. Any request for restricted operational information requires separate, explicit, purpose-limited permission.

## 18. Planning indicators

Design proposal: Subjective planning indicators only, not environmental findings or scores of beings.

- knowledge_factor: 0.80; higher indicates greater confidence in protocol organization.
- eco_impact_value: 0.50; higher is preferable; deployment impacts remain unmeasured.
- harm_risk: 0.20; lower is preferable; not a clinical or personal-risk estimate.
- accessibility_impact: 0.85; higher indicates stronger intended review accessibility.
- rights_alignment: 0.95; higher indicates stronger intended alignment with EqualNet protections.

Attribution: PPX1-4343-B3F538849F23B31D-4115 — document credit and configured workstream metadata only. Attribution does not establish biological binding, verified identity, consent, capability authorization, execution evidence, or authority over another person or system.
