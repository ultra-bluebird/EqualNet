# SPDX-License-Identifier: MIT OR Apache-2.0
"""Thermal discharge guard: corridor-declared, verified limits only; unknown limits are UNRESOLVED, never passed.

A limit counts only when a corridor record carries an authority, a document identifier, a jurisdiction, an
effective date, a basis and verification evidence. Reference candidates quoted from published sources are kept
apart and are never used as limits. The guard returns labels (WITHIN_DECLARED_LIMITS, HOLD, UNRESOLVED) and
actuates nothing. Tier A (assumed). Standard library only.
"""
import csv, json, math, os, sys, hashlib, datetime, unittest

MEDIA = ("canal_water", "soil", "groundwater", "air", "blowdown")
PARAMETERS = {"delta_t_k": "<=", "max_temp_c": "<=", "cycles_of_concentration": "<=", "min_cycles_of_concentration": ">=", "free_chlorine_mg_per_l": "<="}
BASES = ("legal_requirement", "permit_condition", "ecological_advice", "operator_policy")
REQUIRED_FIELDS = ("corridor_id", "medium", "parameter", "value", "unit", "authority", "document_id", "jurisdiction", "effective_date", "basis", "verified_by", "verified_date")

REFERENCE_CANDIDATES = [
    {"item": "Arizona maximum allowed increase in ambient water temperature from a thermal discharge", "values": {"A&Ww": 3.0, "A&Wedw": 3.0, "A&Wc": 1.0}, "unit": "K",
     "source": "Ariz. Admin. Code R18-11-109(C)", "applies_when": "the receiving water's designated use is confirmed in Appendix B", "status": "reference candidate, not a corridor limit"},
    {"item": "ADEQ permit fact sheet for cooling-tower blowdown to an irrigation canal: temperature", "values": {"numeric_standard": None}, "unit": "none",
     "source": "ADEQ AZPDES fact sheet (power-plant blowdown to an SRP canal)", "applies_when": "that permit only", "status": "shows that a canal may have no applicable numeric temperature standard"},
    {"item": "Federal technology-based limits on cooling-tower blowdown (free available chlorine daily max / 30-day average)", "values": {"daily_max": 0.5, "avg_30d": 0.2}, "unit": "mg/L",
     "source": "40 CFR 423.12(b)(7) as quoted in an ADEQ fact sheet", "applies_when": "steam-electric power plants", "status": "reference candidate, applicability to a data-centre corridor not established"},
    {"item": "Cycles of concentration at power-plant cooling towers", "values": {"annual_average_min": 15}, "unit": "cycles",
     "source": "ADWR Fifth Management Plan (power plants)", "applies_when": "steam-electric and combined-cycle plants", "status": "reference candidate, not a data-centre rule"},
    {"item": "Groundwater temperature change limits for shallow geothermal use (Europe)", "values": {"range_min": 3.0, "range_max": 11.0, "ecological_concern_above": "5-6 K"}, "unit": "K",
     "source": "European policy reviews cited in project searches", "applies_when": "European jurisdictions; no Arizona soil or groundwater limit was found", "status": "reference candidate, not applicable to Arizona"},
    {"item": "Air-side limit for rejected heat", "values": {}, "unit": "none", "source": "none found", "applies_when": "not established", "status": "no reference found"},
]


def validate_record(rec, today=None):
    problems = [f for f in REQUIRED_FIELDS if str(rec.get(f, "")).strip() == ""]
    if rec.get("medium") not in MEDIA:
        problems.append("medium_not_recognised")
    if rec.get("parameter") not in PARAMETERS:
        problems.append("parameter_not_recognised")
    if rec.get("basis") not in BASES:
        problems.append("basis_not_recognised")
    try:
        v = float(rec.get("value"))
        if not math.isfinite(v):
            problems.append("value_not_finite")
    except (TypeError, ValueError):
        problems.append("value_not_numeric")
    for f in ("effective_date", "verified_date"):
        try:
            datetime.date.fromisoformat(str(rec.get(f, "")))
        except ValueError:
            problems.append(f + "_not_iso")
    if not problems and datetime.date.fromisoformat(rec["effective_date"]) > (today or datetime.date.today()):
        problems.append("not_yet_effective")
    return problems


def mixed_temperature_rise_k(q_discharge, dt_discharge_k, q_canal):
    """Complete-mixing energy balance: rise = Qd*dTd/(Qd+Qc). A lower bound on near-field rise, not a plume model."""
    if q_discharge < 0 or q_canal < 0 or q_discharge + q_canal <= 0:
        raise ValueError("flows must be non-negative with a positive total")
    return q_discharge * dt_discharge_k / (q_discharge + q_canal)


def evaluate(corridor_id, proposal, registry, required, today=None):
    """proposal: {(medium, parameter): value}. required: iterable of (medium, parameter) the corridor must satisfy.
    Records failing validation are ignored and reported. Where several verified limits exist the stricter one applies."""
    ignored, usable = [], []
    for rec in registry:
        if rec.get("corridor_id") != corridor_id:
            continue
        p = validate_record(rec, today)
        (ignored.append({"record": rec.get("document_id"), "problems": p}) if p else usable.append(rec))
    results, labels = [], []
    for med, par in required:
        recs = [r for r in usable if r["medium"] == med and r["parameter"] == par]
        if (med, par) not in proposal:
            results.append({"medium": med, "parameter": par, "label": "UNRESOLVED", "reason": "no proposed value supplied"})
            labels.append("UNRESOLVED")
            continue
        if not recs:
            results.append({"medium": med, "parameter": par, "label": "UNRESOLVED", "reason": "no verified corridor limit declared"})
            labels.append("UNRESOLVED")
            continue
        op = PARAMETERS[par]
        vals = [float(r["value"]) for r in recs]
        limit = min(vals) if op == "<=" else max(vals)
        ok = proposal[(med, par)] <= limit if op == "<=" else proposal[(med, par)] >= limit
        results.append({"medium": med, "parameter": par, "label": "WITHIN_DECLARED_LIMITS" if ok else "HOLD", "limit_applied": limit, "operator": op,
                        "proposed": proposal[(med, par)], "records": [r["document_id"] for r in recs], "conflicting_limits_declared": len(set(vals)) > 1})
        labels.append(results[-1]["label"])
    overall = "HOLD" if "HOLD" in labels else ("UNRESOLVED" if "UNRESOLVED" in labels or not labels else "WITHIN_DECLARED_LIMITS")
    return {"corridor_id": corridor_id, "overall": overall, "checks": results, "ignored_records": ignored, "actuates": False}


def template_rows():
    return [{f: "" for f in REQUIRED_FIELDS}]


def write_csv(path, rows):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def load_registry(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def run(outdir, registry_csv=None, corridor_id=None, proposal=None, required=None):
    os.makedirs(outdir, exist_ok=True)
    write_csv(os.path.join(outdir, "corridor_limit_template.csv"), template_rows())
    write_csv(os.path.join(outdir, "reference_candidates_not_limits.csv"), [dict(r, values=json.dumps(r["values"])) for r in REFERENCE_CANDIDATES])
    result = None
    if registry_csv and corridor_id:
        result = evaluate(corridor_id, proposal or {}, load_registry(registry_csv), required or [])
        with open(os.path.join(outdir, "guard_result.json"), "w") as f:
            json.dump(result, f, indent=1)
    return result


class Tests(unittest.TestCase):
    GOOD = dict(corridor_id="C1", medium="canal_water", parameter="delta_t_k", value="3.0", unit="K", authority="state agency", document_id="DOC-1",
                jurisdiction="Arizona", effective_date="2020-01-01", basis="permit_condition", verified_by="reviewer", verified_date="2026-12-01")

    def test_no_declared_limit_is_unresolved_not_pass(self):
        r = evaluate("C1", {("canal_water", "delta_t_k"): 0.5}, [], [("canal_water", "delta_t_k")])
        self.assertEqual(r["overall"], "UNRESOLVED")
        self.assertFalse(r["actuates"])

    def test_verified_limit_gives_within_or_hold(self):
        reg = [dict(self.GOOD)]
        self.assertEqual(evaluate("C1", {("canal_water", "delta_t_k"): 2.9}, reg, [("canal_water", "delta_t_k")])["overall"], "WITHIN_DECLARED_LIMITS")
        self.assertEqual(evaluate("C1", {("canal_water", "delta_t_k"): 3.1}, reg, [("canal_water", "delta_t_k")])["overall"], "HOLD")

    def test_unverified_or_incomplete_records_are_ignored(self):
        bad = dict(self.GOOD, verified_by="")
        r = evaluate("C1", {("canal_water", "delta_t_k"): 0.1}, [bad], [("canal_water", "delta_t_k")])
        self.assertEqual(r["overall"], "UNRESOLVED")
        self.assertIn("verified_by", r["ignored_records"][0]["problems"])
        future = dict(self.GOOD, effective_date="2999-01-01")
        self.assertIn("not_yet_effective", validate_record(future))

    def test_stricter_of_conflicting_limits_applies_and_is_reported(self):
        reg = [dict(self.GOOD), dict(self.GOOD, document_id="DOC-2", value="1.0")]
        r = evaluate("C1", {("canal_water", "delta_t_k"): 2.0}, reg, [("canal_water", "delta_t_k")])
        self.assertEqual(r["overall"], "HOLD")
        self.assertTrue(r["checks"][0]["conflicting_limits_declared"])
        self.assertEqual(r["checks"][0]["limit_applied"], 1.0)

    def test_hold_beats_unresolved_and_minimum_cycles_use_greater_than(self):
        reg = [dict(self.GOOD), dict(self.GOOD, medium="blowdown", parameter="min_cycles_of_concentration", value="4", unit="cycles", document_id="DOC-3")]
        prop = {("canal_water", "delta_t_k"): 5.0, ("blowdown", "min_cycles_of_concentration"): 5.0}
        req = [("canal_water", "delta_t_k"), ("soil", "delta_t_k"), ("blowdown", "min_cycles_of_concentration")]
        r = evaluate("C1", prop, reg, req)
        self.assertEqual(r["overall"], "HOLD")
        labels = {(c["medium"], c["parameter"]): c["label"] for c in r["checks"]}
        self.assertEqual(labels[("blowdown", "min_cycles_of_concentration")], "WITHIN_DECLARED_LIMITS")
        self.assertEqual(labels[("soil", "delta_t_k")], "UNRESOLVED")

    def test_other_corridors_records_do_not_leak(self):
        r = evaluate("C2", {("canal_water", "delta_t_k"): 0.1}, [dict(self.GOOD)], [("canal_water", "delta_t_k")])
        self.assertEqual(r["overall"], "UNRESOLVED")

    def test_reference_candidates_are_never_limits(self):
        self.assertTrue(all("not" in r["status"] or "no reference" in r["status"] or "shows" in r["status"] for r in REFERENCE_CANDIDATES))
        self.assertTrue(all(set(r) == {"item", "values", "unit", "source", "applies_when", "status"} for r in REFERENCE_CANDIDATES))

    def test_mixing_balance(self):
        self.assertAlmostEqual(mixed_temperature_rise_k(1.0, 10.0, 9.0), 1.0)
        with self.assertRaises(ValueError):
            mixed_temperature_rise_k(0.0, 5.0, 0.0)

    def test_end_to_end(self):
        import tempfile
        d = tempfile.mkdtemp()
        write_csv(d + "/reg.csv", [self.GOOD])
        r = run(d + "/out", d + "/reg.csv", "C1", {("canal_water", "delta_t_k"): 1.0}, [("canal_water", "delta_t_k")])
        self.assertEqual(r["overall"], "WITHIN_DECLARED_LIMITS")
        self.assertTrue(os.path.exists(d + "/out/reference_candidates_not_limits.csv"))


if __name__ == "__main__":
    unittest.main()
