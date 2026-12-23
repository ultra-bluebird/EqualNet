#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Institutional fairness metrics without sensitive profiles (object 43) and tier separation checks (object 44).
# [design] Metrics describe institutions and are computed from minimal per-case records with no person identifier. Small groups are
# merged and small rates suppressed. The group-size floor K_MIN is a design parameter with no empirical basis here.
# [policy] CyberLaw tiers classify interests and carry protections that can only grow. CyberRank layers are private or institutional
# duties. Neither is ever published as a rank, and neither feeds an access decision.

from __future__ import annotations

from dataclasses import dataclass, fields

K_MIN = 10
MODES = ("SPEECH", "AAC", "TEXT", "SIGN", "OTHER_STATED", "NOT_STATED")
ALLOWED_FIELDS = {"case_token", "mode", "completed", "decision", "explained", "appeal_status"}
VALUES = {"mode": MODES, "completed": ("YES", "NO", "UNKNOWN"), "decision": ("GRANTED", "DENIED", "PENDING"), "explained": ("YES", "NO"),
          "appeal_status": ("NONE", "FILED_SUCCEEDED", "FILED_FAILED", "FILED_PENDING")}


def validate(rec: dict) -> list:
    p = [f"field not allowed: {k}" for k in rec if k not in ALLOWED_FIELDS]
    for k, allowed in VALUES.items():
        if k in rec and rec[k] not in allowed:
            p.append(f"bad value for {k}")
    return p


def _rate(num: int, den: int):
    return "SUPPRESSED" if den < K_MIN else round(num / den, 4)


def aggregate(records: list) -> dict:
    for r in records:
        bad = validate(r)
        if bad:
            raise ValueError("; ".join(bad))
    norm = [{**r, "mode": r.get("mode", "NOT_STATED")} for r in records]
    sizes = {}
    for r in norm:
        sizes[r["mode"]] = sizes.get(r["mode"], 0) + 1
    group = lambda m: m if sizes[m] >= K_MIN else "FEW_MERGED"
    rows = {}
    for r in norm:
        rows.setdefault(group(r["mode"]), []).append(r)
    out = {}
    for g, rs in sorted(rows.items()):
        done = sum(1 for r in rs if r.get("completed") == "YES")
        known = sum(1 for r in rs if r.get("completed") in ("YES", "NO"))
        denied = [r for r in rs if r.get("decision") == "DENIED"]
        unexplained = sum(1 for r in denied if r.get("explained") == "NO")
        decided = [r for r in rs if r.get("appeal_status") in ("FILED_SUCCEEDED", "FILED_FAILED")]
        failed = sum(1 for r in decided if r["appeal_status"] == "FILED_FAILED")
        out[g] = {"cases": len(rs), "completion_rate": _rate(done, known), "unexplained_denial_rate": _rate(unexplained, len(denied)),
                  "appeal_failure_rate": _rate(failed, len(decided))}
    return out


@dataclass(frozen=True)
class LawTierRecord:
    entity_commitment: str
    law_tier: int
    evidence_refs: tuple
    protections: frozenset


@dataclass(frozen=True)
class RankPersonalRecord:                # host-local, never published
    host_commitment: str
    communication_preferences: tuple


@dataclass(frozen=True)
class RankGovernanceRecord:              # institutional duties only
    institution_commitment: str
    duties: frozenset


def supersede_law_record(prev: LawTierRecord, new: LawTierRecord) -> LawTierRecord:
    if not isinstance(prev, LawTierRecord) or not isinstance(new, LawTierRecord):
        raise TypeError("only law tier records can supersede law tier records")
    if prev.entity_commitment != new.entity_commitment or not 0 <= new.law_tier <= 3:
        raise ValueError("different entity or tier out of range")
    return LawTierRecord(new.entity_commitment, new.law_tier, prev.evidence_refs + new.evidence_refs, prev.protections | new.protections)


def public_view(_record) -> dict:
    return {"status": "NOT_PUBLISHED"}


def publish_duties(r: RankGovernanceRecord) -> dict:
    return {"duties": sorted(r.duties)}


@dataclass(frozen=True)
class AccessRequest:
    request_id: str
    action: str
    authorization_record: str


def run_checks() -> list:
    out = []
    mk = lambda mode, n, **kw: [{"case_token": f"t{mode}{i}", "mode": mode, "completed": "YES" if i < kw.get("yes", n) else "NO", "decision": "PENDING", "explained": "YES", "appeal_status": "NONE"} for i in range(n)]
    out.append(("sensitive fields and out-of-list values are refused", all(validate({"case_token": "t", "implant_model": "x"}) and validate({"mode": "WHEELCHAIR"}) for _ in (0,))))
    agg = aggregate(mk("SPEECH", 100, yes=90) + mk("AAC", 40, yes=20) + mk("SIGN", 3))
    out.append(("rates are correct for groups at or above the floor", agg["SPEECH"]["completion_rate"] == 0.9 and agg["AAC"]["completion_rate"] == 0.5))
    out.append(("a group below the floor is merged and never shown by name", "SIGN" not in agg and "FEW_MERGED" in agg and agg["FEW_MERGED"]["completion_rate"] == "SUPPRESSED"))
    recs = mk("SPEECH", 20) + [{"case_token": "x", "decision": "DENIED", "explained": "NO", "appeal_status": "FILED_FAILED"} for _ in range(4)]
    a2 = aggregate(recs)
    out.append(("a missing mode is NOT_STATED and never inferred, and small denominators are suppressed", "NOT_STATED" not in a2 and a2["FEW_MERGED"]["unexplained_denial_rate"] == "SUPPRESSED"))
    big = aggregate(mk("SPEECH", 20) + [{"case_token": f"d{i}", "decision": "DENIED", "explained": "NO", "appeal_status": "FILED_FAILED"} for i in range(12)])
    out.append(("with enough cases, denial and appeal failure rates are reported", big["NOT_STATED"]["unexplained_denial_rate"] == 1.0 and big["NOT_STATED"]["appeal_failure_rate"] == 1.0))
    flat = str(agg)
    out.append(("the output holds no case tokens and no per-person rows", "case_token" not in flat and not any("tSPEECH" in flat for _ in (0,))))
    out.append(("law tiers and rank records are different types with no conversion", not any(("rank" in n and "law" in n) or "to_rank" in n or "to_law" in n for n in globals())
                and "tier" not in {f.name for f in fields(RankPersonalRecord)} | {f.name for f in fields(RankGovernanceRecord)}
                and "law_tier" in {f.name for f in fields(LawTierRecord)}))
    a = LawTierRecord("e1", 2, ("ev1",), frozenset({"liberty", "integrity"}))
    b = LawTierRecord("e1", 1, ("ev2",), frozenset({"integrity"}))
    s = supersede_law_record(a, b)
    out.append(("reclassifying downward revises the tier label but never removes a protection", s.law_tier == 1 and s.protections == frozenset({"liberty", "integrity"}) and s.evidence_refs == ("ev1", "ev2")))
    try:
        supersede_law_record(a, RankGovernanceRecord("i", frozenset()))
        crossed = False
    except TypeError:
        crossed = True
    out.append(("a rank record cannot supersede a law tier record", crossed))
    out.append(("public views carry no tier, rank, score or layer", all(not any(w in k.lower() or w in str(v).lower() for w in ("tier", "rank", "score", "layer")) for k, v in {**public_view(a), **publish_duties(RankGovernanceRecord("i", frozenset({"equal_access", "appeal"})))}.items())))
    out.append(("access requests have no tier or rank field", all("tier" not in f.name and "rank" not in f.name for f in fields(AccessRequest))))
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
