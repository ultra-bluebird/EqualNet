#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Minimal-disclosure claims (object 22) and a need ledger without ranking (object 24).
# Labels: [design] proposal, [assumption], [policy] project policy, [derived] derived here.
# Rules enforced here: a refusal to disclose or to open a commitment carries no adverse inference; the ledger has
# no cross-colony ordering by need, no score fields, and no function that ranks. Presentation order is a salted hash
# of colony identifiers and carries no information about need. Integer arithmetic only, no floats in records.

from __future__ import annotations

import bisect
import hashlib
import math
from dataclasses import dataclass

# ---------------------------------------------------------------- bands and commitments


def log_band_edges(floor_k: int, ratio: int, max_value: int) -> tuple:
    # Band 0 is [0, floor_k): small counts are never separated, so tiny groups are not singled out [design].
    if floor_k < 2 or ratio < 2 or max_value <= floor_k:
        raise ValueError("need floor_k >= 2, ratio >= 2, and max_value above the floor")
    edges = [0, floor_k]
    while edges[-1] <= max_value:
        edges.append(edges[-1] * ratio)
    return tuple(edges)


def band_index(value: int, edges: tuple) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0 or value >= edges[-1]:
        raise ValueError("value outside the band range")
    return bisect.bisect_right(edges, value) - 1


def band_bounds(index: int, edges: tuple) -> tuple:
    return edges[index], edges[index + 1] - 1


class HysteresisReporter:
    """Reports a new band only when the value clears an edge by a margin, so a value hovering at an edge does not leak
    its exact level through flipping bands [design]. margin_ppm is parts per million of the edge."""

    def __init__(self, edges: tuple, margin_ppm: int) -> None:
        if margin_ppm < 0:
            raise ValueError("margin must not be negative")
        self.edges, self.margin_ppm, self.current = edges, margin_ppm, None

    def report(self, value: int) -> int:
        raw = band_index(value, self.edges)
        if self.current is None:
            self.current = raw
            return raw
        lo, hi = self.edges[self.current], self.edges[self.current + 1]
        if value >= hi + hi * self.margin_ppm // 1_000_000 or (value < lo - lo * self.margin_ppm // 1_000_000):
            self.current = raw
        return self.current


def commit(value: int, salt: bytes, context: bytes) -> str:
    if len(salt) < 16:
        raise ValueError("salt must be at least 16 bytes")
    return hashlib.sha256(b"commit/v1|" + context + b"|" + salt + b"|" + value.to_bytes(8, "big")).hexdigest()


@dataclass(frozen=True)
class DisclosedBand:
    band: int


@dataclass(frozen=True)
class CommittedValue:
    band: int
    commitment: str
    context: bytes


@dataclass(frozen=True)
class NotDisclosed:
    reason_code: str


def audit(record, edges: tuple, opening) -> str:
    # opening is (value, salt) supplied by the host, or None. Declining to open is a host right and carries no inference.
    if isinstance(record, NotDisclosed):
        return "NOT_DISCLOSED_NO_INFERENCE"
    if isinstance(record, DisclosedBand):
        return "BAND_ONLY_NOT_AUDITABLE"
    if opening is None:
        return "NOT_OPENED_NO_INFERENCE"
    value, salt = opening
    if commit(value, salt, record.context) != record.commitment:
        return "INCONSISTENT_COMMITMENT"
    lo, hi = band_bounds(record.band, edges)
    return "CONSISTENT" if lo <= value <= hi else "INCONSISTENT_BAND"


def expected_leak_bits(edges: tuple, prior: str = "linear") -> float:
    # Information a band reveals equals the entropy of the band index, because the band is a function of the value [derived].
    # prior "linear": uniform over [0, N). prior "log": log-uniform over [1, N), floor band weighted by ln(floor).
    n = edges[-1]
    if prior == "linear":
        p = [(edges[i + 1] - edges[i]) / n for i in range(len(edges) - 1)]
    elif prior == "log":
        w = [math.log(edges[1])] + [math.log(edges[i + 1] / edges[i]) for i in range(1, len(edges) - 1)]
        p = [x / sum(w) for x in w]
    else:
        raise ValueError("prior must be linear or log")
    return -sum(x * math.log2(x) for x in p if x > 0)


def worst_relative_uncertainty(edges: tuple, index: int):
    lo, hi = edges[index], edges[index + 1]
    return None if lo == 0 else (hi - 1) / lo - 1


def compare_schemes(max_value: int, floor_k: int, ratios: tuple) -> list:
    rows = [{"scheme": "exact value", "bands": max_value, "leak_linear_bits": math.log2(max_value),
             "leak_log_bits": math.log2(max_value), "worst_relative_uncertainty": 0.0}]
    for r in ratios:
        e = log_band_edges(floor_k, r, max_value)
        rows.append({"scheme": f"bands x{r}", "bands": len(e) - 1, "leak_linear_bits": expected_leak_bits(e, "linear"),
                     "leak_log_bits": expected_leak_bits(e, "log"), "worst_relative_uncertainty": worst_relative_uncertainty(e, 1)})
    return rows


# ---------------------------------------------------------------- need ledger without ranking

KINDS = ("energy_w", "material_kg_per_year")
EFFICIENCY_CONTEXTS = ("thermal_loss", "conversion_loss", "transport_loss", "storage_loss", "none_stated")
FORBIDDEN_WORDS = ("rank", "score", "tier", "priority", "worth", "merit", "usefulness", "value_to_network", "grade", "rating")
ENTRY_FIELDS = ("colony", "period_start_s", "period_end_s", "kind", "material_class", "need_lo", "need_hi",
                "efficiency_ppm", "efficiency_context")


@dataclass(frozen=True)
class NeedEntry:
    colony: str                # opaque commitment, never a rank or a name
    period_start_s: int
    period_end_s: int
    kind: str
    material_class: str        # empty for energy
    need_lo: int               # service need, W or kg per year
    need_hi: int
    efficiency_ppm: int        # local efficiency in parts per million, a physical context and never a merit
    efficiency_context: str

    def problems(self) -> list:
        p = []
        if self.kind not in KINDS:
            p.append("unknown kind")
        if self.kind == "material_kg_per_year" and not self.material_class:
            p.append("material needs a class")
        if self.kind == "energy_w" and self.material_class:
            p.append("energy has no material class")
        if self.period_end_s <= self.period_start_s or self.period_start_s < 0:
            p.append("invalid period")
        if not 0 <= self.need_lo <= self.need_hi:
            p.append("need interval must satisfy 0 <= lo <= hi")
        if not 1 <= self.efficiency_ppm <= 1_000_000:
            p.append("efficiency must be in (0, 1]")
        if self.efficiency_context not in EFFICIENCY_CONTEXTS:
            p.append("unknown efficiency context")
        if len(self.colony) != 64 or set(self.colony) - set("0123456789abcdef"):
            p.append("colony must be a 64-character commitment")
        for text in (self.material_class, self.efficiency_context):
            if any(w in text.lower() for w in FORBIDDEN_WORDS):
                p.append("label contains a ranking or scoring term")
        return p

    def implied_input_range(self) -> tuple:
        # Input needed to deliver the service at the local efficiency, rounded up [derived].
        f = lambda v: -(-v * 1_000_000 // self.efficiency_ppm)
        return f(self.need_lo), f(self.need_hi)


def no_ranking_audit(obj, path: str = "") -> list:
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if any(w in str(k).lower() for w in FORBIDDEN_WORDS):
                found.append(f"{path}/{k}")
            found += no_ranking_audit(v, f"{path}/{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            found += no_ranking_audit(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        if any(w in obj.lower() for w in FORBIDDEN_WORDS):
            found.append(f"{path}='{obj}'")
    return found


class NeedLedger:
    """Append-only. There is no method that orders colonies by need, and no score field."""

    def __init__(self) -> None:
        self._entries: list = []

    def add(self, e: NeedEntry) -> None:
        p = e.problems()
        if p:
            raise ValueError("; ".join(p))
        self._entries.append(e)

    def entries_for(self, colony: str) -> list:
        return [e for e in self._entries if e.colony == colony]

    def totals(self, kind: str, material_class: str = "") -> dict:
        sel = [e for e in self._entries if e.kind == kind and e.material_class == material_class]
        return {"entries": len(sel), "need_lo": sum(e.need_lo for e in sel), "need_hi": sum(e.need_hi for e in sel),
                "input_lo": sum(e.implied_input_range()[0] for e in sel), "input_hi": sum(e.implied_input_range()[1] for e in sel)}

    def supply_coverage_ppm(self, kind: str, supply: int, material_class: str = "") -> tuple:
        t = self.totals(kind, material_class)
        if supply < 0:
            raise ValueError("supply must not be negative")
        cover = lambda need: 1_000_000 if need == 0 else min(1_000_000, supply * 1_000_000 // need)
        return cover(t["input_hi"]), cover(t["input_lo"])      # (low, high) coverage of aggregate need

    def presentation_order(self, period_salt: bytes) -> list:
        # Order depends only on the colony commitment and the salt, never on need or efficiency [design].
        colonies = sorted({e.colony for e in self._entries})
        return sorted(colonies, key=lambda c: hashlib.sha256(period_salt + bytes.fromhex(c)).digest())


def run_checks() -> list:
    out = []
    edges = log_band_edges(10, 10, 10 ** 12)
    out.append(("band edges start with a floor band", edges[:3] == (0, 10, 100)))
    out.append(("values map to bands", band_index(5, edges) == 0 and band_index(10, edges) == 1 and band_index(99, edges) == 1 and band_index(100, edges) == 2))
    out.append(("values past the range are refused", _raises(lambda: band_index(edges[-1], edges))))
    out.append(("every count below the floor is one band", len({band_index(v, edges) for v in range(0, 10)}) == 1))
    salt = bytes(range(16))
    ctx = b"population"
    rec = CommittedValue(band_index(4321, edges), commit(4321, salt, ctx), ctx)
    out.append(("an honest opening is consistent", audit(rec, edges, (4321, salt)) == "CONSISTENT"))
    out.append(("a different value fails the commitment", audit(rec, edges, (4322, salt)) == "INCONSISTENT_COMMITMENT"))
    liar = CommittedValue(band_index(50, edges), commit(4321, salt, ctx), ctx)
    out.append(("a band that does not contain the committed value is caught", audit(liar, edges, (4321, salt)) == "INCONSISTENT_BAND"))
    out.append(("declining to open carries no inference", audit(rec, edges, None) == "NOT_OPENED_NO_INFERENCE"))
    out.append(("non-disclosure carries no inference", audit(NotDisclosed("host_choice"), edges, None) == "NOT_DISCLOSED_NO_INFERENCE"))
    out.append(("a band alone is not auditable", audit(DisclosedBand(3), edges, None) == "BAND_ONLY_NOT_AUDITABLE"))
    out.append(("a short salt is refused", _raises(lambda: commit(1, b"short", ctx))))
    out.append(("the context separates commitments", commit(7, salt, b"a") != commit(7, salt, b"b")))

    one = (0, 1000)
    out.append(("one band over everything leaks nothing", abs(expected_leak_bits(one)) < 1e-12))
    eq = tuple(range(0, 1025, 128))
    out.append(("eight equal bands leak three bits", abs(expected_leak_bits(eq) - 3.0) < 1e-9))
    rows = compare_schemes(10 ** 12, 10, (2, 10, 100))
    out.append(("coarser bands leak fewer bits than finer bands and than the exact value, under both priors",
                all(rows[0][k] > rows[1][k] > rows[2][k] > rows[3][k] for k in ("leak_linear_bits", "leak_log_bits"))))
    out.append(("a log-uniform prior reveals more per band than a linear prior", all(r["leak_log_bits"] > r["leak_linear_bits"] for r in rows[1:])))
    out.append(("a log prior with 13 bands reveals at most log2(13) bits", rows[2]["leak_log_bits"] <= math.log2(13) + 1e-9))
    out.append(("an unknown prior is refused", _raises(lambda: expected_leak_bits(edges, "other"))))
    out.append(("coarser bands leave more relative uncertainty", rows[1]["worst_relative_uncertainty"] < rows[2]["worst_relative_uncertainty"] < rows[3]["worst_relative_uncertainty"]))

    edges2 = log_band_edges(10, 10, 10 ** 6)
    hyst = HysteresisReporter(edges2, 100_000)
    seen = [hyst.report(v) for v in (95, 105, 98, 102, 99, 101)]
    plain = [band_index(v, edges2) for v in (95, 105, 98, 102, 99, 101)]
    out.append(("a value hovering at an edge flips bands without hysteresis", len(set(plain)) == 2 and sum(a != b for a, b in zip(plain, plain[1:])) >= 4))
    out.append(("hysteresis holds one band while the value hovers", len(set(seen)) == 1))
    out.append(("hysteresis follows a clear move", HysteresisReporter(edges2, 100_000).report(50) == 1 and
                (lambda h: (h.report(50), h.report(500))[1])(HysteresisReporter(edges2, 100_000)) == 2))

    A, B = "ab" * 32, "cd" * 32
    ledger = NeedLedger()
    ledger.add(NeedEntry(A, 0, 100, "energy_w", "", 1000, 2000, 500_000, "thermal_loss"))
    ledger.add(NeedEntry(B, 0, 100, "energy_w", "", 10 ** 6, 2 * 10 ** 6, 1_000_000, "none_stated"))
    ledger.add(NeedEntry(A, 0, 100, "material_kg_per_year", "silicate", 50, 60, 800_000, "transport_loss"))
    out.append(("implied input divides by efficiency", ledger.entries_for(A)[0].implied_input_range() == (2000, 4000)))
    t = ledger.totals("energy_w")
    out.append(("totals add intervals", t["need_lo"] == 1001000 and t["input_lo"] == 1002000))
    out.append(("coverage of aggregate need is one fraction", ledger.supply_coverage_ppm("energy_w", 2_000_000)[0] < 1_000_000))
    out.append(("a surplus covers all of the need", ledger.supply_coverage_ppm("energy_w", 10 ** 9) == (1_000_000, 1_000_000)))
    out.append(("an empty class needs nothing", ledger.supply_coverage_ppm("material_kg_per_year", 0, "unlisted") == (1_000_000, 1_000_000)))
    out.append(("bad entries are refused", all(_raises(lambda e=e: NeedLedger().add(e)) for e in (
        NeedEntry(A, 0, 100, "energy_w", "", 5, 1, 500_000, "none_stated"),
        NeedEntry(A, 0, 100, "energy_w", "", 1, 2, 0, "none_stated"),
        NeedEntry(A, 0, 100, "energy_w", "", 1, 2, 500_000, "poor_management"),
        NeedEntry(A, 0, 100, "material_kg_per_year", "", 1, 2, 500_000, "none_stated"),
        NeedEntry("short", 0, 100, "energy_w", "", 1, 2, 500_000, "none_stated"),
        NeedEntry(A, 0, 100, "material_kg_per_year", "priority_ore", 1, 2, 500_000, "none_stated")))))
    o1 = ledger.presentation_order(b"period one")
    o2 = ledger.presentation_order(b"period two")
    out.append(("presentation order is a permutation of the colonies", sorted(o1) == sorted(o2) == sorted([A, B])))
    swap = NeedLedger()
    swap.add(NeedEntry(A, 0, 100, "energy_w", "", 10 ** 9, 10 ** 9, 1_000_000, "none_stated"))
    swap.add(NeedEntry(B, 0, 100, "energy_w", "", 1, 1, 1_000_000, "none_stated"))
    out.append(("order ignores need: swapping the need values leaves the order unchanged", swap.presentation_order(b"period one") == o1))
    orders = {tuple(ledger.presentation_order(b"s%d" % i)) for i in range(20)}
    out.append(("different salts produce both orders over twenty draws", len(orders) == 2))
    out.append(("ledger outputs carry no ranking terms", no_ranking_audit({"totals": t, "order": o1, "entries": [e.__dict__ for e in ledger.entries_for(A)]}) == []))
    out.append(("the audit catches a rank field", no_ranking_audit({"colony": A, "need_rank": 1}) == ["/need_rank"]))
    out.append(("the audit catches a scoring label", len(no_ranking_audit({"label": "priority colony"})) == 1))
    out.append(("the ledger has no ordering-by-need method", not any(n for n in dir(NeedLedger) if any(w in n for w in ("rank", "sort", "score", "order_by", "top")))))
    return out


def _raises(fn) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print("DISCLOSURE VERSUS AUDITABILITY (population up to 1e12, floor band below 10)")
    for r in compare_schemes(10 ** 12, 10, (2, 10, 100)):
        wu = r["worst_relative_uncertainty"]
        print(f"  {r['scheme']:12s} bands {r['bands']:>14}  leak {r['leak_linear_bits']:.2f} bits (linear prior), "
              f"{r['leak_log_bits']:.2f} bits (log prior)  worst relative uncertainty {'-' if wu is None else format(wu, '.2f')}")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
