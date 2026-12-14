# CyberLaw and Machine-Checkable Fairness: A Conceptual Foundation

## Status

This is a design proposal. It reviews a supplied research report on Earth-Mars governance time and fairness. The report is supplied material, unpinned and unreviewed, and it is not law. "CyberLaw" is the report's coined idea for cosmic-scale procedure and is treated here as project vocabulary, not an established legal field or any jurisdiction's law. This document is advisory only and takes no action in the world. Credit: bostrom18sd2ujv24ual9c9pshtxys6j8knh6xaead9ye7 (credit only; no consent, authentication, or external authority is implied).

## What the report establishes

| Claim | Status |
|---|---|
| One-way Earth-Mars light time runs from about 3 to about 22 minutes | The report cites a NASA relay guide. From its distances (54.6 and 400.2 million km), my arithmetic gives about 3.0 and 22.2 minutes. The report's 22.4 and 44.8 are slightly high. |
| Clocks on Mars tick about 477 microseconds per day faster than Earth's geoid, varying by about 226 | Evidence. NIST study [96][98]. |
| DTN is operational in NASA's Near Space Network and Deep Space Network | Evidence. NASA reports completion of its DTN project in January 2026 [95]. |
| Solar conjunction cuts the direct link for about two weeks every 26 months | Commonly stated and used in the report. Not verified here against a primary NASA page. |
| Arrow's result, the FLP result, and the 3f+1 Byzantine bound | Standard results. Not rechecked here. |
| Outer Space Treaty Articles II, VI, and IX | Treaty text [81]. No status check was run. |

## Internal findings (from my reading and arithmetic)

- **Execution time:** The stated formula adds 30 minutes on top of the audit window, and the tables do not. In the near case the formula gives 14:00 UTC on the day the table gives 13:30.
- **Time base:** Durations are given "in Earth seconds" but listed in UTC. Leap seconds make UTC unsuitable for measuring a duration. Use a monotonic scale for durations and ordering, and UTC for display.
- **Attested cast time:** Distance neutrality depends on the signed local cast time being trustworthy. The report has no rule for attesting it.
- **Collateral:** The deposit rule for non-revealers ties participation to wealth.
- **Standing criteria:** The test for non-human standing depends on capacities.
- **Scope of Arrow:** Arrow's result applies to ranked choices among three or more options. Yes-or-no proposals avoid it, and the project should say which procedures it covers.
- **Blackout simulation:** The pause-and-shift arithmetic is consistent. The 14 days plus 30 minutes shift applies to every later deadline.

## What "machine-provable fairness" can mean

- It means a property of a recorded timeline that a program can check from timestamps, hashes, and signatures. It does not mean the outcome is just.
- No absolute fairness exists for all ranked choices (Arrow). Consensus under delay needs declared timeouts (FLP). Both limits are accepted, and the fairness rule is stated in advance.
- Cryptographic properties (hiding, receipt-freeness, delay functions, threshold security) rest on external proofs and audited libraries, not on this repository's checks.

## CyberLaw in this project's vocabulary

The report extends space law in three ways. EqualNet adds a fourth.

- **From States to persons:** Procedural standing to commit, reveal, audit, and be counted, without creating new sovereignty.
- **From territory to time:** The law fixes when an act is deemed to occur, using a committed and attested timestamp, not delivery time.
- **From appropriation to stewardship:** Resources, data, and orbital slots are governed by benefit-sharing and due-regard duties.
- **From capacity-conditioned to unconditional standing (project proposal):** Every being keeps equal standing. What varies is the procedure for taking part, such as a trustee seat or a held record. Standing is never denied because a being cannot commit or reveal.

## Machine-checkable invariants

| Name | Plain statement | Checkable by code alone |
|---|---|---|
| distanceneutrality | A vote is valid if its signature and eligibility hold, its attested cast time is at or before close, and its receipt is within the allowance. Distance plays no part. | Yes, given attested times |
| fixedallowance | The propagation allowance is the same for every proposal. | Yes |
| orderinvariance | The tally depends only on the set of valid votes. | Yes, by shuffle tests |
| nohiddenreveal | No reveal is accepted before commit close plus the allowance. | Yes |
| binding | One commit per voter, and a reveal must match its commit hash. | Yes |
| noearlyexecution | Execution before the single published execution time is invalid. | Yes, once one formula is chosen |
| blackoutinvariance | Clear deliberation time is the same near or far, with the extension published in advance. | Yes, given a published ephemeris |
| clockfields | Every timestamp carries proper, coordinate, and governance fields. | Yes |
| affectednodequorum | A binding decision carries threshold shares from every affected node. | Yes, given a published key list |
| nonrevealrecorded | A non-reveal is recorded, never erased, and never changes standing. | Yes |
| localemergencyexempt | Life-critical local action never waits and is reported afterward. | Partly |
| cryptographic properties | Hiding, receipt-freeness, delay functions, and threshold security. | No |

## Equal-standing amendments (design proposals)

- No deposit, collateral, or credential is required for taking part.
- Standing never depends on capacities or on proving a capacity.
- A being that cannot commit or reveal gets a trustee seat or a held record, never a denial.
- Silence is never consent, and a non-reveal never reduces standing or ordinary assistance.
- Refusal, pause, or withdrawal never reduces standing or protections.
- Emergency local action is exempt from every waiting rule.

## Integration path (proposal)

1. A timeline schema and checker that replays the report's test vectors, including the execution-time mismatch as a seeded failure.
2. Lua rules that deny early execution and hold on unattested times, in the style of the existing consent rules.
3. A teaching lesson and a README row.
4. Cryptographic proofs stay outside this repository until an audited library, pinned revision, and your explicit approval exist.

## Unresolved

- The single execution-time formula, the attested-clock method, and the time scale are not chosen.
- No pinned revision or SHA-256 commitment exists for the report.
- Mars relay orbiter timing and the conjunction figures were not verified against primary sources.

## Sources

- [Delay/Disruption Tolerant Networking (NASA)](https://www.nasa.gov/communicating-with-missions/delay-disruption-tolerant-networking/)
- [A comparative study of time on Mars with lunar and terrestrial clocks (NIST, arXiv)](https://arxiv.org/html/2507.21388v1)
- [Time runs faster on Mars (ScienceDaily)](https://www.sciencedaily.com/releases/2025/12/251228074458.htm)
- [Outer Space Treaty text (U.S. State Department archive)](https://2009-2017.state.gov/t/isn/5181.htm)
