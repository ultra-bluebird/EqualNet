#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Space-law mapping (object 28). Separates law (with jurisdiction, source, date, and status) from project policy.
# This is a research mapping and not legal advice. Statuses are as of the stated dates and can change. Provision summaries
# are paraphrases. Whether a project test is lawful or unlawful anywhere is not decided here.

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

RELATIONS = ("law_applies_to_parties_only", "project_goes_further", "in_tension_with_law", "partial_overlap",
             "law_divergent_by_jurisdiction", "no_legal_counterpart_found")


@dataclass(frozen=True)
class Instrument:
    key: str
    title: str
    kind: str                     # treaty, statute, or political_instrument
    jurisdiction: str
    enacted: str
    in_force: str
    status: str
    status_as_of: str             # ISO date of the source status
    sources: tuple


@dataclass(frozen=True)
class Provision:
    key: str
    instrument: str
    ref: str
    summary: str                  # paraphrase, kept short on purpose
    binds: str


@dataclass(frozen=True)
class Mapping:
    project_test: str
    objects: str
    relation: str
    provisions: tuple
    note: str


INSTRUMENTS = (
    Instrument("OST", "Treaty on Principles Governing the Activities of States in the Exploration and Use of Outer Space, including the Moon and Other Celestial Bodies",
               "treaty", "international; binds States Parties", "opened for signature 1967-01-27 (GA res. 2222 (XXI), 1966-12-19)", "1967-10-10",
               "118 States Parties as of 2026-01-01; Malaysia acceded 2025-10-21", "2026-01-01",
               ("UNOOSA treaty text", "Vermont Journal of Environmental Law, Oct 2026", "UNOOSA treaty status page")),
    Instrument("MOON", "Agreement Governing the Activities of States on the Moon and Other Celestial Bodies",
               "treaty", "international; binds its 17 parties", "adopted 1979-12-05 (GA res. 34/68); opened for signature 1979-12-18", "1984-07-11",
               "17 parties and 11 signatories at UN Treaty Collection status of 2026-12-03; Saudi Arabia's withdrawal took effect 2024-01-05; United States is not a party",
               "2026-12-03", ("UN Treaty Collection status page", "UN Treaty Series vol. 1363", "University of Oslo treaty text")),
    Instrument("US_51_USC_51303", "51 U.S.C. section 51303, asteroid resource and space resource rights", "statute",
               "United States; applies to United States citizens", "Pub. L. 114-90, title IV, section 402(a), 2015-11-25", "as enacted 2015-11-25",
               "text current through Pub. L. 119-154 (2026-12-02) on the House Office of the Law Revision Counsel site", "2026-12-02", ("uscode.house.gov",)),
    Instrument("LU_2017", "Luxembourg Law of 20 July 2017 on the exploration and use of space resources", "statute",
               "Luxembourg; applies to authorised operators", "2017-07-20", "2017-07-20 publication (entry into force date not retrieved)",
               "English translation on the Luxembourg Space Agency site, page dated 2026-02-04; amendments not checked", "2026-02-04",
               ("Luxembourg Space Agency", "Legilux")),
    Instrument("ARTEMIS", "Artemis Accords", "political_instrument", "signatory governments", "2020 (date from memory, not retrieved)", "not retrieved",
               "79 signatories as of December 2026 per the US State Department; legal character not retrieved", "2026-12-14", ("US Department of State",)),
)

PROVISIONS = (
    Provision("OST_I", "OST", "Art. I", "Exploration and use is for the benefit of all countries and is the province of all mankind; free for exploration and use by all States.", "States Parties"),
    Provision("OST_II", "OST", "Art. II", "Outer space, including the moon and other celestial bodies, is not subject to national appropriation by claim of sovereignty, use or occupation, or any other means.", "States Parties"),
    Provision("OST_VI", "OST", "Art. VI", "States bear international responsibility for national activities, including those of non-governmental entities, which need authorisation and continuing supervision by the appropriate State.", "States Parties"),
    Provision("OST_IX", "OST", "Art. IX", "Parties act with due regard to other parties, avoid harmful contamination and adverse changes to Earth's environment, and consult before activities that could harmfully interfere.", "States Parties"),
    Provision("OST_XI", "OST", "Art. XI", "Parties conducting activities inform the UN Secretary-General, the public and scientific community of nature, conduct, locations and results, to the greatest extent feasible and practicable.", "States Parties"),
    Provision("OST_XII", "OST", "Art. XII", "Stations, installations, equipment and vehicles on the moon and other celestial bodies are open to representatives of other parties on reciprocity, with advance notice.", "States Parties"),
    Provision("MOON_5_3", "MOON", "Art. 5(3)", "Parties promptly inform the Secretary-General and others of phenomena that could endanger life or health and of any indication of organic life.", "17 parties"),
    Provision("MOON_7", "MOON", "Art. 7", "Parties take measures to prevent disruption of the existing environmental balance of the moon and harmful contamination.", "17 parties"),
    Provision("MOON_11_2_3", "MOON", "Art. 11(2)-(3)", "The moon is not subject to national appropriation; surface, subsurface and resources in place do not become property of any State, organisation, entity or person.", "17 parties"),
    Provision("MOON_11_5_7", "MOON", "Art. 11(5) and (7)", "Parties undertake to establish an international regime for exploitation of resources, aimed at orderly development, rational management, wider use and equitable sharing.", "17 parties"),
    Provision("US_51303", "US_51_USC_51303", "section 51303", "A US citizen engaged in commercial recovery is entitled to the resource obtained, including to possess, own, transport, use and sell it, in accordance with applicable law and US international obligations.", "US citizens"),
    Provision("LU_1_2", "LU_2017", "Arts. 1 and 2", "Space resources are capable of being owned; exploration or use requires a written mission authorisation.", "operators under Luxembourg law"),
    Provision("ARTEMIS_8", "ARTEMIS", "Section 8", "Space resource utilisation should comply with the Outer Space Treaty and benefit humankind.", "signatory governments"),
)

MAPPINGS = (
    Mapping("unknown_life_never_treated_as_vacant", "23", "no_legal_counterpart_found", (), "Treaty texts retrieved set no vacancy test. Project policy."),
    Mapping("positive_detection_stands_until_review_retracts", "23", "no_legal_counterpart_found", (), "Project policy."),
    Mapping("indication_of_organic_life_goes_to_review", "23", "partial_overlap", ("MOON_5_3",),
            "Moon Agreement obliges its 17 parties to report any indication of organic life. The project test also holds the volume pending review for everyone."),
    Mapping("claims_are_time_limited_use_not_property", "21", "law_applies_to_parties_only", ("OST_II", "OST_VI", "MOON_11_2_3"),
            "Art. II binds States Parties and Art. VI routes private activity through State authorisation. A claim framed as expiring use, with no sovereignty or ownership, is a framing choice; whether any occupation amounts to appropriation is a legal question not decided here."),
    Mapping("domestic_resource_ownership_diverges", "21", "law_divergent_by_jurisdiction", ("US_51303", "LU_1_2", "MOON_11_2_3", "ARTEMIS_8"),
            "US and Luxembourg statutes allow ownership of extracted resources while Moon Agreement Art. 11(3) denies ownership to parties. Project terms must not assume one answer."),
    Mapping("renewal_never_by_silence_and_lapse_without_penalty", "21", "no_legal_counterpart_found", (), "Project policy."),
    Mapping("dispute_path_with_neutral_unresolved_state", "21", "partial_overlap", ("OST_IX",),
            "OST Art. IX consultation is State to State and before potentially harmful activity. The project path serves any affected party and has a neutral unresolved state."),
    Mapping("proportionality_of_occupation_to_need", "25", "project_goes_further", ("MOON_11_5_7",),
            "Moon Art. 11(7) names equitable sharing as a purpose of a regime parties must establish. No formula relating occupation to need was found in the retrieved texts."),
    Mapping("environmental_balance_and_contamination", "26", "project_goes_further", ("OST_IX", "MOON_7"),
            "Treaties protect environmental balance and avoid harmful contamination. The project adds equal protection forms for organisms, ecosystems and unknown life."),
    Mapping("equal_protection_floor_for_every_class", "26", "no_legal_counterpart_found", (), "Treaty provisions retrieved do not create standing for beings. Project policy."),
    Mapping("breach_ladder_without_loss_of_standing", "27", "no_legal_counterpart_found", (), "Project policy for project processes. It is not a treaty enforcement mechanism."),
    Mapping("minimal_disclosure_versus_reporting_duties", "22", "in_tension_with_law", ("OST_XI", "MOON_5_3"),
            "State reporting duties are the State's and are not waived by project minimal disclosure. Keep law-required reports separate from host-private data."),
    Mapping("non_interference_versus_open_installations", "27", "in_tension_with_law", ("OST_XII",),
            "Art. XII visits on reciprocity with notice can meet project non-interference commitments only if the commitments carve out treaty-required access."),
)

PROJECT_TESTS_EXPECTED = 13


def problems(today: str) -> list:
    p = []
    inst = {i.key: i for i in INSTRUMENTS}
    prov = {x.key: x for x in PROVISIONS}
    if len(inst) != len(INSTRUMENTS) or len(prov) != len(PROVISIONS):
        p.append("duplicate keys")
    for i in INSTRUMENTS:
        for f in ("title", "kind", "jurisdiction", "enacted", "in_force", "status", "status_as_of"):
            if not getattr(i, f).strip():
                p.append(f"{i.key}: {f} is empty")
        if i.kind not in ("treaty", "statute", "political_instrument") or not i.sources:
            p.append(f"{i.key}: kind or sources invalid")
        try:
            date.fromisoformat(i.status_as_of)
        except ValueError:
            p.append(f"{i.key}: status_as_of is not an ISO date")
    for x in PROVISIONS:
        if x.instrument not in inst:
            p.append(f"{x.key}: unknown instrument")
        if len(x.summary) > 260:
            p.append(f"{x.key}: summary too long, possible copying")
    names = [m.project_test for m in MAPPINGS]
    if len(set(names)) != len(names):
        p.append("duplicate project tests")
    for m in MAPPINGS:
        if m.relation not in RELATIONS:
            p.append(f"{m.project_test}: unknown relation")
        if any(k not in prov for k in m.provisions):
            p.append(f"{m.project_test}: unknown provision")
        if m.relation == "no_legal_counterpart_found" and m.provisions:
            p.append(f"{m.project_test}: no-counterpart mapping cites law")
        if m.relation != "no_legal_counterpart_found" and not m.provisions:
            p.append(f"{m.project_test}: law relation without a provision")
    return p


def staleness_days(status_as_of: str, today: str) -> int:
    return (date.fromisoformat(today) - date.fromisoformat(status_as_of)).days


def run_checks() -> list:
    out = []
    today = "2026-12-23"
    out.append(("the registry is complete and consistent", problems(today) == []))
    out.append(("every instrument carries jurisdiction, date, status and an as-of date", all(i.jurisdiction and i.in_force and i.status and i.status_as_of for i in INSTRUMENTS)))
    out.append(("every law-bearing mapping cites a provision with a bound party", all(all(next(p for p in PROVISIONS if p.key == k).binds for k in m.provisions) for m in MAPPINGS)))
    out.append(("the project tests are all listed once", len({m.project_test for m in MAPPINGS}) == len(MAPPINGS) == PROJECT_TESTS_EXPECTED))
    out.append(("project-only tests cite no law", all(not m.provisions for m in MAPPINGS if m.relation == "no_legal_counterpart_found")))
    out.append(("at least one tension with law is recorded", any(m.relation == "in_tension_with_law" for m in MAPPINGS)))
    out.append(("law divergence between jurisdictions is recorded", any(m.relation == "law_divergent_by_jurisdiction" for m in MAPPINGS)))
    out.append(("the Moon Agreement status is dated December 2026", next(i for i in INSTRUMENTS if i.key == "MOON").status_as_of == "2026-12-03"))
    out.append(("staleness is counted in days", staleness_days("2026-12-03", "2026-12-23") == 20))
    out.append(("a mapping with a missing provision is caught", len(_with_bad_mapping()) > 0))
    out.append(("a bad as-of date is caught", len(_with_bad_date()) > 0))
    out.append(("an overlong summary is caught", len(_with_long_summary()) > 0))
    out.append(("no provision is described as binding everyone", all("all States" not in p.binds and "everyone" not in p.binds for p in PROVISIONS)))
    return out


def _with_bad_mapping() -> list:
    global MAPPINGS
    saved = MAPPINGS
    try:
        MAPPINGS = saved + (Mapping("x", "0", "project_goes_further", ("NOPE",), ""),)
        return problems("2026-12-23")
    finally:
        MAPPINGS = saved


def _with_bad_date() -> list:
    global INSTRUMENTS
    saved = INSTRUMENTS
    try:
        INSTRUMENTS = saved + (Instrument("Z", "t", "treaty", "j", "e", "f", "s", "not-a-date", ("s",)),)
        return problems("2026-12-23")
    finally:
        INSTRUMENTS = saved


def _with_long_summary() -> list:
    global PROVISIONS
    saved = PROVISIONS
    try:
        PROVISIONS = saved + (Provision("L", "OST", "x", "y" * 300, "States Parties"),)
        return problems("2026-12-23")
    finally:
        PROVISIONS = saved


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print("SPACE-LAW MAPPING (as of 2026-12-23; not legal advice)")
    for i in INSTRUMENTS:
        print(f"  {i.key:16s} {i.jurisdiction} | in force {i.in_force} | {i.status} (as of {i.status_as_of})")
    counts = {}
    for m in MAPPINGS:
        counts[m.relation] = counts.get(m.relation, 0) + 1
    print("  relations:", counts)
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
