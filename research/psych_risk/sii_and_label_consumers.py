#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# SII band contribution (object 35) and classification kept separate from authorization (object 36).
# [supplied] SII LOW, MID, HIGH contribute 0, 10, 20 cooldown minutes. No source defines a scalar behind SII, and its spelling question is
# open in the supplied material, so the scalar is recorded as UNDEFINED and no expansion of the acronym is invented here.
# [policy] A label describes an operating condition. It is never eligibility, worth, ranking, or a diagnosis, and it reaches only
# consumers whose declared use has been reviewed. No consumers are enumerated in the material I could read, so none are pre-approved.

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import Enum


class SiiBand(Enum):
    LOW = "LOW"
    MID = "MID"
    HIGH = "HIGH"


class RiskLabel(Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


SII_COOLDOWN_MINUTES = {SiiBand.LOW: 0, SiiBand.MID: 10, SiiBand.HIGH: 20}
SII_SCALAR = "UNDEFINED"


def parse_sii(text) -> dict:
    if text is None:
        return {"status": "INVALID_MISSING", "band": None, "cooldown_minutes": None}
    if not isinstance(text, str):
        return {"status": "INVALID_TYPE", "band": None, "cooldown_minutes": None}
    if text == "MEDIUM":
        return {"status": "REJECTED_RISK_LABEL_SPELLING", "band": None, "cooldown_minutes": None}
    if text not in SiiBand.__members__:
        return {"status": "INVALID_UNKNOWN_BAND", "band": None, "cooldown_minutes": None}
    band = SiiBand[text]
    return {"status": "VALID", "band": band, "cooldown_minutes": SII_COOLDOWN_MINUTES[band]}


def parse_risk_label(text) -> dict:
    if text == "MID":
        return {"status": "REJECTED_SII_SPELLING", "label": None}
    if not isinstance(text, str) or text not in RiskLabel.__members__:
        return {"status": "INVALID_UNKNOWN_LABEL", "label": None}
    return {"status": "VALID", "label": RiskLabel[text]}


def sii_from_scalar(_value) -> dict:
    return {"status": "UNDEFINED_NO_SOURCE_SCALAR", "band": None}


ALLOWED_EFFECTS = frozenset({"PACING_ADJUSTMENT", "COOLDOWN_SUGGESTION", "OFFER_HUMAN_SUPPORT", "ACCESSIBILITY_ACCOMMODATION"})
FORBIDDEN_EFFECTS = frozenset({"DENY_BASIC_SERVICE", "ELIGIBILITY_DECISION", "RANKING", "PRICING", "THIRD_PARTY_DISCLOSURE",
                               "DISCIPLINE", "EXCLUSION_FROM_PARTICIPATION"})


@dataclass(frozen=True)
class Consumer:
    consumer_id: str
    purpose: str
    effects: tuple
    blocks_basic_service: bool
    host_can_reverse: bool
    correction_route: bool
    human_fallback: bool
    retention_s: int


def review(c: Consumer) -> tuple:
    bad = FORBIDDEN_EFFECTS & set(c.effects)
    if bad or c.blocks_basic_service:
        return "REJECTED", "forbidden effect or blocks basic service: " + ",".join(sorted(bad) or ["blocks_basic_service"])
    if not c.purpose.strip() or not c.effects or not set(c.effects) <= ALLOWED_EFFECTS:
        return "NEEDS_REVIEW", "purpose missing or an effect is not on the allowed list"
    if not (c.host_can_reverse and c.correction_route and c.human_fallback) or c.retention_s != 0:
        return "NEEDS_REVIEW", "needs host reversal, a correction route, human fallback, and no retention"
    return "APPROVED_DESCRIPTIVE_USE", "declared use is a non-punitive adjustment"


class LabelGate:
    def __init__(self) -> None:
        self._approved: set = set()

    def register(self, c: Consumer) -> str:
        status, _ = review(c)
        if status == "APPROVED_DESCRIPTIVE_USE":
            self._approved.add(c.consumer_id)
        else:
            self._approved.discard(c.consumer_id)
        return status

    def release(self, consumer_id: str, label: RiskLabel):
        return label if consumer_id in self._approved else None


@dataclass(frozen=True)
class AuthorizationRequest:
    request_id: str
    action: str
    authorization_record: str


def run_checks() -> list:
    out = []
    out.append(("SII bands map to 0, 10 and 20 cooldown minutes", [parse_sii(b)["cooldown_minutes"] for b in ("LOW", "MID", "HIGH")] == [0, 10, 20]))
    out.append(("the two enums cannot be confused: MEDIUM is refused as SII and MID as a risk label",
                parse_sii("MEDIUM")["status"] == "REJECTED_RISK_LABEL_SPELLING" and parse_risk_label("MID")["status"] == "REJECTED_SII_SPELLING"
                and parse_sii("mid")["status"] == "INVALID_UNKNOWN_BAND"))
    out.append(("missing and wrong-type SII are separate invalid statuses", parse_sii(None)["status"] == "INVALID_MISSING" and parse_sii(10)["status"] == "INVALID_TYPE"))
    out.append(("no scalar underlies SII: any scalar is refused and the scalar is recorded as undefined",
                sii_from_scalar(0.5)["status"] == "UNDEFINED_NO_SOURCE_SCALAR" and SII_SCALAR == "UNDEFINED"))
    good = Consumer("pacing_helper", "adjust response pacing", ("PACING_ADJUSTMENT", "OFFER_HUMAN_SUPPORT"), False, True, True, True, 0)
    out.append(("a non-punitive, reversible, correctable consumer is approved", review(good)[0] == "APPROVED_DESCRIPTIVE_USE"))
    out.append(("any forbidden effect or a block on basic service is rejected",
                all(review(Consumer("x", "p", (e,), False, True, True, True, 0))[0] == "REJECTED" for e in FORBIDDEN_EFFECTS)
                and review(Consumer("x", "p", ("PACING_ADJUSTMENT",), True, True, True, True, 0))[0] == "REJECTED"))
    out.append(("missing safeguards, retention, an unknown effect or an empty purpose need review",
                all(review(c)[0] == "NEEDS_REVIEW" for c in (
                    Consumer("x", "p", ("PACING_ADJUSTMENT",), False, False, True, True, 0), Consumer("x", "p", ("PACING_ADJUSTMENT",), False, True, False, True, 0),
                    Consumer("x", "p", ("PACING_ADJUSTMENT",), False, True, True, False, 0), Consumer("x", "p", ("PACING_ADJUSTMENT",), False, True, True, True, 60),
                    Consumer("x", "p", ("SOMETHING_NEW",), False, True, True, True, 0), Consumer("x", " ", ("PACING_ADJUSTMENT",), False, True, True, True, 0)))))
    gate = LabelGate()
    out.append(("an unregistered or unapproved consumer receives no label",
                gate.release("anyone", RiskLabel.HIGH) is None and gate.register(Consumer("bad", "p", ("RANKING",), False, True, True, True, 0)) == "REJECTED"
                and gate.release("bad", RiskLabel.HIGH) is None))
    gate.register(good)
    out.append(("an approved consumer receives the label, and a later failed review withdraws it",
                gate.release("pacing_helper", RiskLabel.MEDIUM) is RiskLabel.MEDIUM
                and gate.register(Consumer("pacing_helper", "p", ("RANKING",), False, True, True, True, 0)) == "REJECTED"
                and gate.release("pacing_helper", RiskLabel.MEDIUM) is None))
    out.append(("authorization requests have no label field, so a label cannot authorize or deny",
                all("label" not in f.name and "risk" not in f.name for f in fields(AuthorizationRequest))))
    return out


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
