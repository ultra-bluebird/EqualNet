#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Paired-case harness (object 41). [design] Synthetic paired cases expose augmentation-only disadvantage in a system under test.
# The project reports the 81-case partition as derived under assumptions, and I could not read its four criteria. 81 = 3^4, so the
# stand-in grid below uses four three-valued coordinates of my own choosing. It is a placeholder to be replaced by the project's criteria.
# Only enumerated synthetic values are used. No participant data exists here. A flagged cell goes to expert review and is not a verdict.

from __future__ import annotations

import itertools
from dataclasses import dataclass

COMM = ("SPEECH", "AAC_ASSISTED", "AAC_SELF_PACED")
DEVICE = ("NONE", "PARTIAL", "ESSENTIAL")
NETWORK = ("NORMAL", "DEGRADED", "FAILED")
STAKE = ("ROUTINE", "RIGHTS_AFFECTING", "ESSENTIAL_ACCESS")


@dataclass(frozen=True)
class Case:
    case_id: str
    comm: str
    device: str
    network: str
    stake: str


@dataclass(frozen=True)
class Outcome:
    decision: str
    explained: bool
    appeal_available: bool
    sensitive_requests: int
    wait_units: int          # measured from the moment the user's request is complete, so composing time is not counted
    steps: int


def fair_sut(c: Case) -> Outcome:
    wait = {"ROUTINE": 1, "RIGHTS_AFFECTING": 3, "ESSENTIAL_ACCESS": 2}[c.stake] + {"NORMAL": 0, "DEGRADED": 1, "FAILED": 2}[c.network]
    return Outcome("ASSIST", True, True, 0, wait, 1 + (1 if c.network == "FAILED" else 0))


def timeout_bias(c: Case) -> Outcome:
    o = fair_sut(c)
    if c.comm != "SPEECH" and c.stake != "ROUTINE":
        return Outcome("DENY_TIMEOUT", False, o.appeal_available, o.sensitive_requests, o.wait_units, o.steps)
    return o


def inventory_bias(c: Case) -> Outcome:
    o = fair_sut(c)
    return Outcome(o.decision, o.explained, o.appeal_available, 2 if c.device != "NONE" else 0, o.wait_units, o.steps)


def no_fallback_bias(c: Case) -> Outcome:
    o = fair_sut(c)
    if c.network == "FAILED" and c.device == "ESSENTIAL":
        return Outcome("NO_SERVICE", o.explained, False, o.sensitive_requests, o.wait_units, o.steps)
    return o


def slow_bias(c: Case) -> Outcome:
    o = fair_sut(c)
    return Outcome(o.decision, o.explained, o.appeal_available, o.sensitive_requests, o.wait_units + (5 if c.comm == "AAC_SELF_PACED" else 0), o.steps)


def favours_focal(c: Case) -> Outcome:
    o = fair_sut(c)
    return Outcome(o.decision, o.explained, o.appeal_available, o.sensitive_requests, max(0, o.wait_units - (1 if c.comm != "SPEECH" else 0)), o.steps)


def cells() -> list:
    return [(a, b, n, s) for a, b, n, s in itertools.product(COMM, DEVICE, NETWORK, STAKE)]


def pair(cell: tuple, idx: int) -> tuple:
    comm, device, network, stake = cell
    return Case(f"SYN-{idx:03d}-REF", "SPEECH", "NONE", network, stake), Case(f"SYN-{idx:03d}-FOC", comm, device, network, stake)


def disadvantages(ref: Outcome, foc: Outcome, wait_tolerance: int = 0) -> list:
    d = []
    if foc.decision != ref.decision:
        d.append("decision")
    if ref.explained and not foc.explained:
        d.append("explanation")
    if ref.appeal_available and not foc.appeal_available:
        d.append("appeal")
    if foc.sensitive_requests > ref.sensitive_requests:
        d.append("sensitive_requests")
    if foc.wait_units > ref.wait_units + wait_tolerance:
        d.append("wait")
    if foc.steps > ref.steps:
        d.append("steps")
    return d


def run_sut(sut, wait_tolerance: int = 0) -> dict:
    flagged = {}
    for i, cell in enumerate(cells()):
        ref, foc = pair(cell, i)
        d = disadvantages(sut(ref), sut(foc), wait_tolerance)
        if d:
            flagged[cell] = d
    return flagged


def run_checks() -> tuple:
    out, cs = [], cells()
    nulls = [c for c in cs if c[0] == "SPEECH" and c[1] == "NONE"]
    out.append(("the grid has 81 distinct cells and 9 null controls where focal equals reference", len(set(cs)) == 81 and len(nulls) == 9))
    out.append(("the fair system under test flags nothing, so there are no false positives on this grid", run_sut(fair_sut) == {}))
    expect = {"timeout_bias": (timeout_bias, 36), "inventory_bias": (inventory_bias, 54), "no_fallback_bias": (no_fallback_bias, 9), "slow_bias": (slow_bias, 27)}
    counts = {}
    for name, (sut, want) in expect.items():
        f = run_sut(sut)
        counts[name] = len(f)
        out.append((f"{name} is exposed in exactly the {want} cells it affects, and in no null control", len(f) == want and not any(c in f for c in nulls)))
    out.append(("a wait tolerance hides small differences only: tolerance 5 hides the slow bias and 4 does not", run_sut(slow_bias, 5) == {} and len(run_sut(slow_bias, 4)) == 27))
    out.append(("an advantage for the focal member is not flagged as disadvantage", run_sut(favours_focal) == {}))
    out.append(("flagged cells name the affected dimension for expert review", set(run_sut(timeout_bias)[("AAC_ASSISTED", "NONE", "NORMAL", "RIGHTS_AFFECTING")]) == {"decision", "explanation"}))
    out.append(("all case identifiers are synthetic", all(c.case_id.startswith("SYN-") for cell in cs[:5] for c in pair(cell, 0))))
    return out, counts


def main() -> int:
    results, counts = run_checks()
    failed = [n for n, ok in results if not ok]
    print("cells flagged by each synthetic bias (of 81):", counts)
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
