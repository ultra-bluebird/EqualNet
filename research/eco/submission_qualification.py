# SPDX-License-Identifier: MIT OR Apache-2.0
"""Submission qualification as a formal, pure predicate that sends nothing.

Q(material) holds only if (calibrated) AND (verified) AND (corridor limits declared and verified for every required
parameter). Each requirement is PASS, FAIL or UNKNOWN. Any FAIL gives DENY; otherwise any UNKNOWN gives UNRESOLVED;
only all-PASS gives ALLOW, which means eligible for human submission review, never submission. A claim that a
requirement does not apply needs an applicability review record, otherwise it is UNKNOWN. The function reads
only its argument, performs no input or output, and returns data. Tier A (assumed). Standard library only.
"""
import ast, copy, unittest
from eco_noncompensatory_checks import ALLOW, UNRESOLVED, DENY, join_all

PASS, FAIL, UNKNOWN = "PASS", "FAIL", "UNKNOWN"


def check_calibrated(m):
    c = m.get("calibration") or {}
    st = c.get("status")
    if st == "calibrated":
        return (PASS, "calibration record " + str(c["record_id"])) if c.get("record_id") else (UNKNOWN, "calibrated is claimed without a record id")
    if st == "failed":
        return FAIL, "calibration failed"
    if st == "not_applicable":
        return (PASS, "applicability review " + str(c["applicability_review_id"])) if c.get("applicability_review_id") else (UNKNOWN, "not applicable is claimed without an applicability review")
    return UNKNOWN, "not calibrated"


def check_verified(m):
    v = m.get("verification") or {}
    st = v.get("status")
    if st == "verified":
        return (PASS, "verification record " + str(v["record_id"])) if v.get("record_id") and v.get("scope") else (UNKNOWN, "verified is claimed without a record id and scope")
    if st == "failed":
        return FAIL, "verification failed"
    return UNKNOWN, "not verified"


def check_limits(m):
    cl = m.get("corridor_limits") or {}
    required = list(cl.get("required_parameters") or [])
    if not required:
        return UNKNOWN, "no required parameters are named"
    declared = cl.get("declared") or []
    for d in declared:
        if d.get("floor") is not None and d.get("ceiling") is not None and d["floor"] > d["ceiling"]:
            return FAIL, "a declared limit has its floor above its ceiling"
    missing = [p for p in required if not any(d.get("parameter") == p and d.get("verified") and (d.get("floor") is not None or d.get("ceiling") is not None) for d in declared)]
    return (UNKNOWN, "no verified limit for: " + ", ".join(missing)) if missing else (PASS, "verified limits declared for every required parameter")


REQUIREMENTS = (("calibrated", check_calibrated), ("verified", check_verified), ("corridor_limits_declared", check_limits))


def qualify(material):
    results = {name: fn(material) for name, fn in REQUIREMENTS}
    status = {k: v[0] for k, v in results.items()}
    if FAIL in status.values():
        cls = DENY
    elif UNKNOWN in status.values():
        cls = UNRESOLVED
    else:
        cls = ALLOW
    return {"id": material.get("id"), "requirements": status, "reasons": {k: v[1] for k, v in results.items()}, "classification": cls,
            "eligible_for_human_submission_review": cls == ALLOW, "sends": False, "action": "none"}


def qualify_all(materials):
    out = [qualify(m) for m in materials]
    counts = {c: sum(1 for r in out if r["classification"] == c) for c in (ALLOW, UNRESOLVED, DENY)}
    return {"results": out, "counts": counts, "sends": False}


def _m(id_, cal, ver, scope=None, limits=None):
    return {"id": id_, "calibration": {"status": cal}, "verification": {"status": ver, "record_id": "session-tests" if ver == "verified" else None, "scope": scope},
            "corridor_limits": {"required_parameters": limits or [], "declared": []}}


CURRENT_MATERIAL = [
    _m("reference_evapotranspiration_conformance", "not_applicable", "verified", "published worked examples only", ["evapotranspiration"]),
    _m("closure_fault_detection_study", "not_calibrated", "not_verified", None, ["closure_residual"]),
    _m("dry_versus_evaporative_pairing", "not_calibrated", "not_verified", None, ["onsite_water", "energy"]),
    _m("thermal_discharge_guard", "not_calibrated", "not_verified", None, ["delta_t", "cycles_of_concentration"]),
    _m("evidence_bundle_encoding", "not_applicable", "not_verified", None, []),
    _m("append_only_commitment_ledger", "not_applicable", "not_verified", None, []),
    _m("data_contract_validator", "not_applicable", "not_verified", None, []),
    _m("evidence_state_upgrade_conditions", "not_applicable", "not_verified", None, []),
]


class Tests(unittest.TestCase):
    def full(self):
        return {"id": "x", "calibration": {"status": "calibrated", "record_id": "CAL-1"}, "verification": {"status": "verified", "record_id": "VER-1", "scope": "s"},
                "corridor_limits": {"required_parameters": ["a"], "declared": [{"parameter": "a", "floor": 1.0, "ceiling": 2.0, "verified": True}]}}

    def test_all_pass_is_only_eligible_for_review_and_sends_nothing(self):
        r = qualify(self.full())
        self.assertEqual(r["classification"], ALLOW)
        self.assertTrue(r["eligible_for_human_submission_review"])
        self.assertFalse(r["sends"])
        self.assertEqual(r["action"], "none")

    def test_each_requirement_is_necessary(self):
        for key, mutate in (("calibrated", lambda m: m.update(calibration={"status": "not_calibrated"})), ("verified", lambda m: m.update(verification={"status": "not_verified"})),
                            ("corridor_limits_declared", lambda m: m["corridor_limits"].update(declared=[]))):
            m = self.full()
            mutate(m)
            r = qualify(m)
            self.assertEqual(r["requirements"][key], UNKNOWN)
            self.assertEqual(r["classification"], UNRESOLVED)
            self.assertFalse(r["eligible_for_human_submission_review"])

    def test_fail_dominates_unknown_and_pass(self):
        m = self.full()
        m["verification"] = {"status": "failed"}
        m["calibration"] = {"status": "not_calibrated"}
        self.assertEqual(qualify(m)["classification"], DENY)

    def test_not_applicable_needs_a_review_and_cannot_be_substituted_silently(self):
        m = self.full()
        m["calibration"] = {"status": "not_applicable"}
        self.assertEqual(qualify(m)["requirements"]["calibrated"], UNKNOWN)
        m["calibration"] = {"status": "not_applicable", "applicability_review_id": "APP-1"}
        self.assertEqual(qualify(m)["requirements"]["calibrated"], PASS)

    def test_unverified_or_one_sided_missing_limits_do_not_qualify(self):
        m = self.full()
        m["corridor_limits"]["declared"][0]["verified"] = False
        self.assertEqual(qualify(m)["requirements"]["corridor_limits_declared"], UNKNOWN)
        m = self.full()
        m["corridor_limits"]["required_parameters"] = ["a", "b"]
        self.assertEqual(qualify(m)["requirements"]["corridor_limits_declared"], UNKNOWN)
        m = self.full()
        m["corridor_limits"]["declared"][0].update(floor=3.0, ceiling=2.0)
        self.assertEqual(qualify(m)["classification"], DENY)

    def test_predicate_is_pure_and_deterministic(self):
        m = self.full()
        before = copy.deepcopy(m)
        a, b = qualify(m), qualify(m)
        self.assertEqual(m, before)
        self.assertEqual(a, b)

    def test_module_imports_nothing_that_could_send(self):
        banned = {"socket", "urllib", "http", "requests", "smtplib", "subprocess", "os", "shutil", "ftplib", "ssl", "asyncio", "json", "sys"}
        with open(__file__, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                names |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom):
                names.add((n.module or "").split(".")[0])
        self.assertEqual(names & banned, set())
        self.assertNotIn("open(", "".join(l for l in open(__file__, encoding="utf-8").read().split("def test_module_imports")[0].splitlines(True) if "open(" in l and "with open" not in l))

    def test_nothing_in_the_current_material_qualifies(self):
        out = qualify_all(CURRENT_MATERIAL)
        self.assertEqual(out["counts"][ALLOW], 0)
        self.assertEqual(out["counts"][UNRESOLVED], len(CURRENT_MATERIAL))
        self.assertFalse(any(r["eligible_for_human_submission_review"] for r in out["results"]))


if __name__ == "__main__":
    unittest.main()
