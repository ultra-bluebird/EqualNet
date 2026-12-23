#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Psych band (object 32), combined risk label (object 33), envelope and invalid-input statuses (object 34).
# [supplied] NORMAL <= 0.40, MODERATE 0.40 to 0.70, with 0.70 kept as MODERATE (the "Strained" side); HIGH above 0.70.
# [design] label = f(psych band index + RoH utilization), cut-points 0.80 and 1.80, equality goes to the more protective label.
# [assumption] psych domain is [0, 1]. The RoH ceiling value is a required input: the supplied excerpt names a ceiling but its number
# did not render, so no default is built in. A label describes an interaction condition. It is never worth, eligibility, or a diagnosis.
# Exact fractions are used so 0.40, 0.70 and 0.80 are true boundaries. Values above the ceiling get their own status and no label.

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

NORMAL, MODERATE, HIGH_BAND = "NORMAL", "MODERATE", "HIGH"
LOW, MEDIUM, HIGH_LABEL = "LOW", "MEDIUM", "HIGH"
BAND_INDEX = {NORMAL: 0, MODERATE: 1, HIGH_BAND: 2}
LABEL_ORDER = {LOW: 0, MEDIUM: 1, HIGH_LABEL: 2}
EDGE_NORMAL, EDGE_MODERATE = Fraction(2, 5), Fraction(7, 10)
CUT_MEDIUM, CUT_HIGH = Fraction(4, 5), Fraction(9, 5)
NON_FINITE_WORDS = {"nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}


@dataclass(frozen=True)
class RohRaw:
    value: object            # raw RoH, same units as the ceiling


@dataclass(frozen=True)
class RohUtilization:
    value: object            # RoH already divided by its ceiling


def exact(x):
    if x is None:
        return None, "INVALID_MISSING"
    if isinstance(x, bool):
        return None, "INVALID_TYPE"
    if isinstance(x, Fraction):
        return x, None
    if isinstance(x, int):
        return Fraction(x), None
    if isinstance(x, float):
        return (Fraction(repr(x)), None) if math.isfinite(x) else (None, "INVALID_NON_FINITE")
    if isinstance(x, Decimal):
        return (Fraction(x), None) if x.is_finite() else (None, "INVALID_NON_FINITE")
    if isinstance(x, str):
        if x.strip().lower() in NON_FINITE_WORDS:
            return None, "INVALID_NON_FINITE"
        try:
            return Fraction(x.strip()), None
        except (ValueError, ZeroDivisionError):
            return None, "INVALID_TYPE"
    return None, "INVALID_TYPE"


def psych_band(psych, psych_max=Fraction(1)) -> dict:
    p, bad = exact(psych)
    if bad:
        return {"status": bad, "band": None}
    if p < 0 or p > psych_max:
        return {"status": "INVALID_OUT_OF_DOMAIN", "band": None}
    band = NORMAL if p <= EDGE_NORMAL else MODERATE if p <= EDGE_MODERATE else HIGH_BAND
    return {"status": "VALID", "band": band}


def risk_label(psych, roh, ceiling) -> dict:
    out = {"status": None, "label": None, "psych_band": None, "utilization": None, "score": None}
    c, bad = exact(ceiling)
    if bad or c <= 0:
        out["status"] = "INVALID_CEILING"
        return out
    pb = psych_band(psych)
    out["psych_band"] = pb["band"]
    if pb["status"] != "VALID":
        out["status"] = pb["status"]
        return out
    if isinstance(roh, RohRaw):
        r, bad = exact(roh.value)
        u = None if bad else r / c
    elif isinstance(roh, RohUtilization):
        u, bad = exact(roh.value)
    else:
        out["status"] = "REJECTED_UNTYPED_ROH"        # say whether the value is raw or already normalized
        return out
    if bad:
        out["status"] = bad
        return out
    out["utilization"] = u
    if u < 0:
        out["status"] = "INVALID_OUT_OF_DOMAIN"
        return out
    if u > 1:
        out["status"] = "ENVELOPE_VIOLATION"           # never clipped, never labelled
        return out
    score = BAND_INDEX[pb["band"]] + u
    out["score"] = score
    out["label"] = HIGH_LABEL if score >= CUT_HIGH else MEDIUM if score >= CUT_MEDIUM else LOW
    out["status"] = "VALID"
    return out


def run_checks() -> list:
    F, out = Fraction, []
    pb = lambda x: psych_band(x)["band"]
    out.append(("psych edges: 0.40 is NORMAL, just above is MODERATE", pb("0.40") == NORMAL and pb("0.4000001") == MODERATE and pb("0.3999999") == NORMAL))
    out.append(("psych edges: 0.70 is MODERATE, just above is HIGH", pb("0.70") == MODERATE and pb("0.7000001") == HIGH_BAND and pb(0.7) == MODERATE and pb(0.4) == NORMAL))
    C = F(3, 10)                                         # test fixture only, not the project ceiling
    lab = lambda p, u: risk_label(p, RohRaw(u * C), C)["label"]
    counts, mono = {LOW: 0, MEDIUM: 0, HIGH_LABEL: 0}, True
    grid = [[lab(F(i, 100), F(j, 100)) for j in range(101)] for i in range(101)]
    for i in range(101):
        for j in range(101):
            counts[grid[i][j]] += 1
            if i < 100:
                mono &= LABEL_ORDER[grid[i][j]] <= LABEL_ORDER[grid[i + 1][j]]
            if j < 100:
                mono &= LABEL_ORDER[grid[i][j]] <= LABEL_ORDER[grid[i][j + 1]]
    out.append(("the label never falls when either input rises, on a 101 x 101 grid", mono))
    out.append(("structure: MODERATE is never LOW, NORMAL is never HIGH, HIGH psych is always HIGH",
                all(grid[i][j] != LOW for i in range(41, 71) for j in range(101)) and all(grid[i][j] != HIGH_LABEL for i in range(0, 41) for j in range(101))
                and all(grid[i][j] == HIGH_LABEL for i in range(71, 101) for j in range(101))))
    out.append(("cut-point 0.80 is inclusive for NORMAL and MODERATE; 0.79 is not",
                lab(F(1, 10), F(79, 100)) == LOW and lab(F(1, 10), F(80, 100)) == MEDIUM and lab(F(1, 2), F(79, 100)) == MEDIUM and lab(F(1, 2), F(80, 100)) == HIGH_LABEL))
    out.append(("both transitions fire at the same 80% of the ceiling", CUT_MEDIUM - 0 == F(4, 5) and CUT_HIGH - 1 == F(4, 5)))
    out.append(("RoH equal to the ceiling is VALID and at most HIGH, and RoH above it is an ENVELOPE_VIOLATION with no label",
                risk_label("0.1", RohRaw(C), C)["status"] == "VALID" and risk_label("0.1", RohRaw(C + F(1, 1000)), C)["status"] == "ENVELOPE_VIOLATION"
                and risk_label("0.9", RohRaw(2 * C), C)["label"] is None))
    bad = [risk_label("0.1", RohRaw(v), C)["status"] for v in (None, float("nan"), float("inf"), "inf", True, "abc", -1)]
    out.append(("missing, non-finite, wrong-type and negative RoH get separate invalid statuses and no label",
                bad == ["INVALID_MISSING", "INVALID_NON_FINITE", "INVALID_NON_FINITE", "INVALID_NON_FINITE", "INVALID_TYPE", "INVALID_TYPE", "INVALID_OUT_OF_DOMAIN"]))
    out.append(("invalid psych and invalid ceiling are also separate", risk_label(None, RohRaw(0), C)["status"] == "INVALID_MISSING"
                and risk_label(1.5, RohRaw(0), C)["status"] == "INVALID_OUT_OF_DOMAIN" and risk_label("0.1", RohRaw(0), 0)["status"] == "INVALID_CEILING"))
    out.append(("no double normalization: a bare number is refused, and a utilization used as raw fails loudly",
                risk_label("0.1", 0.5, C)["status"] == "REJECTED_UNTYPED_ROH" and risk_label("0.1", RohRaw("0.9"), C)["status"] == "ENVELOPE_VIOLATION"
                and risk_label("0.1", RohUtilization("0.9"), C)["label"] == MEDIUM))
    out.append(("raw and utilization routes agree when used correctly", risk_label("0.5", RohRaw(F(27, 100)), C)["label"] == risk_label("0.5", RohUtilization("0.9"), C)["label"]))
    return out, counts


def main() -> int:
    results, counts = run_checks()
    failed = [n for n, ok in results if not ok]
    print(f"grid labels (101 x 101, fixture ceiling): {counts}")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
