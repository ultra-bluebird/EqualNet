# SPDX-License-Identifier: MIT OR Apache-2.0
"""PFAS destruction verification at a system boundary: mass in versus mass out.

All masses are for a stated batch or period across one control volume. Targeted compound mass gives a targeted
destruction efficiency; a fluorine balance (grams of fluorine) gives mineralisation and closure. A non-detect is a
censored value with upper bound equal to the detection limit, never zero. Inputs carry relative standard uncertainty, and
intervals use a coverage factor. Classification: ALLOW only if every outlet is sampled, replicates and products-of-
incomplete-destruction methods are declared, targeted destruction, mineralisation and closure all pass, none judged on
point values. Vendor or document claims are not inputs. Required levels come from the caller; none is assumed.
Tier A (assumed). Standard library only.
"""
import unittest
import eco_noncompensatory_checks as K

ATOMIC_MASS = {"H": 1.008, "C": 12.011, "N": 14.007, "O": 15.999, "F": 18.998, "S": 32.06}


def f_mass_fraction(formula):
    total = sum(ATOMIC_MASS[e] * n for e, n in formula.items())
    return ATOMIC_MASS["F"] * formula.get("F", 0) / total


def mass_interval(m, k=2.0):
    if m is None:
        return None
    if not m.get("detected", True):
        dl = m.get("detection_limit_g")
        return (0.0, dl) if dl is not None and dl >= 0 else None
    x, u = m.get("mass_g"), m.get("u_rel")
    if x is None or u is None or x < 0 or u < 0:
        return None
    return (max(0.0, x * (1 - k * u)), x * (1 + k * u))


def _sum(ivs):
    if not ivs or any(i is None for i in ivs):
        return None
    return (sum(i[0] for i in ivs), sum(i[1] for i in ivs))


def required_detection_limit_g(target_in_interval, de_min):
    """Largest outlet detection limit (grams) that still lets a non-detect verify de_min."""
    return target_in_interval[0] * (1.0 - de_min)


def _ratio_bounds(num_lo, num_hi, den_lo, den_hi):
    c = [n / d for n in (num_lo, num_hi) for d in (den_lo, den_hi)]
    return (min(c), max(c))


def verify(case, req, k=2.0):
    cls, out = {}, {}
    declared, sampled = set(case.get("outlets_declared") or ()), set(case.get("outlets_sampled") or ())
    cls["all_outlets_sampled"] = K.ALLOW if declared and declared <= sampled else K.UNRESOLVED
    cls["replicates"] = K.ALLOW if case.get("replicates", 0) >= req["min_replicates"] else K.UNRESOLVED
    cls["pic_methods_declared"] = K.ALLOW if case.get("pic_methods") else K.UNRESOLVED
    t_in, t_out = mass_interval(case.get("target_in"), k), mass_interval(case.get("target_out"), k)
    de = None
    if t_in and t_out and t_in[0] > 0:
        de = (1 - t_out[1] / t_in[0], 1 - t_out[0] / t_in[1])
        out["required_detection_limit_g"] = required_detection_limit_g(t_in, req["de_min"])
    out["targeted_destruction"] = de
    cls["targeted_destruction"] = K.classify_value({"value": de, "unit": "fraction"}, K.make_corridor("de", "fraction", floor=req["de_min"], verified=True))
    tof_in = mass_interval(case.get("organic_f_in"), k)
    if_in, if_out = mass_interval(case.get("inorganic_f_in"), k), mass_interval(case.get("inorganic_f_out"), k)
    res = _sum([mass_interval(m, k) for m in case.get("residual_organic_f_out") or ()]) if case.get("residual_organic_f_out") else None
    mineral = closure = frac = None
    if tof_in and tof_in[0] > 0 and if_in and if_out:
        mineral = (if_out[0] - if_in[1], if_out[1] - if_in[0])
        frac = _ratio_bounds(mineral[0], mineral[1], tof_in[0], tof_in[1])
        if res:
            closure = _ratio_bounds(mineral[0] + res[0], mineral[1] + res[1], tof_in[0], tof_in[1])
    out.update(mineralisation_fraction=frac, fluorine_closure=closure)
    c_cls = K.classify_value({"value": closure, "unit": "fraction"}, K.make_corridor("closure", "fraction", floor=req["closure_lo"], ceiling=req["closure_hi"], verified=True))
    cls["fluorine_closure"] = K.UNRESOLVED if c_cls == K.DENY else c_cls
    m_cls = K.classify_value({"value": frac, "unit": "fraction"}, K.make_corridor("min", "fraction", floor=req["mineralisation_min"], verified=True))
    cls["mineralisation"] = K.UNRESOLVED if (m_cls == K.DENY and cls["fluorine_closure"] != K.ALLOW) else m_cls
    return {"classification": K.join_all(cls.values()), "classes": cls, "intervals": out, "claims_from_documents_used": False, "actuates": False}


REQ = {"de_min": 0.999, "mineralisation_min": 0.8, "closure_lo": 0.8, "closure_hi": 1.2, "min_replicates": 3}


def good_case():
    return {"target_in": {"mass_g": 10.0, "u_rel": 0.03}, "target_out": {"mass_g": 0.0004, "u_rel": 0.2},
            "organic_f_in": {"mass_g": 7.0, "u_rel": 0.03}, "inorganic_f_in": {"mass_g": 0.05, "u_rel": 0.2}, "inorganic_f_out": {"mass_g": 6.6, "u_rel": 0.03},
            "residual_organic_f_out": [{"mass_g": 0.10, "u_rel": 0.2}, {"mass_g": 0.02, "u_rel": 0.2}],
            "outlets_declared": ["liquid", "stack", "solids", "scrubber"], "outlets_sampled": ["liquid", "stack", "solids", "scrubber"], "replicates": 3,
            "pic_methods": ["targeted_semivolatile", "volatile_canister", "non_targeted_hrms"]}


class Tests(unittest.TestCase):
    def test_fluorine_fraction_of_known_compounds(self):
        self.assertAlmostEqual(f_mass_fraction({"C": 8, "H": 1, "F": 15, "O": 2}), 0.688, places=3)
        self.assertAlmostEqual(f_mass_fraction({"C": 8, "H": 1, "F": 17, "O": 3, "S": 1}), 0.646, places=3)

    def test_a_well_measured_case_is_allowed(self):
        r = verify(good_case(), REQ)
        self.assertEqual(r["classification"], K.ALLOW, r["classes"])
        self.assertTrue(r["intervals"]["targeted_destruction"][0] > 0.9999)
        self.assertFalse(r["claims_from_documents_used"])

    def test_targeted_only_evidence_cannot_verify_destruction(self):
        c = good_case()
        for k in ("organic_f_in", "inorganic_f_in", "inorganic_f_out", "residual_organic_f_out"):
            c.pop(k)
        r = verify(c, REQ)
        self.assertEqual(r["classification"], K.UNRESOLVED)
        self.assertEqual(r["classes"]["targeted_destruction"], K.ALLOW)

    def test_high_targeted_destruction_does_not_offset_transformation_to_other_organofluorine(self):
        c = good_case()
        c["inorganic_f_out"] = {"mass_g": 3.0, "u_rel": 0.03}
        c["residual_organic_f_out"] = [{"mass_g": 3.7, "u_rel": 0.03}, {"mass_g": 0.02, "u_rel": 0.2}]
        r = verify(c, REQ)
        self.assertEqual(r["classes"]["fluorine_closure"], K.ALLOW)
        self.assertEqual(r["classes"]["targeted_destruction"], K.ALLOW)
        self.assertEqual(r["classes"]["mineralisation"], K.DENY)
        self.assertEqual(r["classification"], K.DENY)

    def test_poor_fluorine_closure_is_unresolved_not_a_verdict(self):
        c = good_case()
        c["inorganic_f_out"] = {"mass_g": 4.3, "u_rel": 0.03}
        c["residual_organic_f_out"] = [{"mass_g": 0.1, "u_rel": 0.2}]
        r = verify(c, REQ)
        self.assertEqual(r["classes"]["fluorine_closure"], K.UNRESOLVED)
        self.assertEqual(r["classes"]["mineralisation"], K.UNRESOLVED)
        self.assertEqual(r["classification"], K.UNRESOLVED)
        c["inorganic_f_out"] = {"mass_g": 11.8, "u_rel": 0.03}
        self.assertEqual(verify(c, REQ)["classes"]["fluorine_closure"], K.UNRESOLVED)

    def test_an_unsampled_outlet_or_missing_methods_or_few_replicates_block_allow(self):
        for mutate in (lambda c: c.update(outlets_sampled=["liquid", "stack"]), lambda c: c.update(pic_methods=[]), lambda c: c.update(replicates=2)):
            c = good_case()
            mutate(c)
            self.assertEqual(verify(c, REQ)["classification"], K.UNRESOLVED)

    def test_non_detects_are_censored_and_the_detection_limit_decides(self):
        c = good_case()
        t_in = mass_interval(c["target_in"])
        limit = required_detection_limit_g(t_in, REQ["de_min"])
        c["target_out"] = {"detected": False, "detection_limit_g": limit * 0.9}
        self.assertEqual(verify(c, REQ)["classes"]["targeted_destruction"], K.ALLOW)
        c["target_out"] = {"detected": False, "detection_limit_g": limit * 1.1}
        self.assertEqual(verify(c, REQ)["classes"]["targeted_destruction"], K.UNRESOLVED)
        c["target_out"] = {"detected": False}
        self.assertEqual(verify(c, REQ)["classes"]["targeted_destruction"], K.UNRESOLVED)

    def test_wide_uncertainty_prevents_verification(self):
        c = good_case()
        c["inorganic_f_out"] = {"mass_g": 6.6, "u_rel": 0.10}
        self.assertEqual(verify(c, REQ)["classes"]["mineralisation"], K.UNRESOLVED)

    def test_destruction_that_demonstrably_fails_is_denied(self):
        c = good_case()
        c["target_out"] = {"mass_g": 5.0, "u_rel": 0.03}
        self.assertEqual(verify(c, REQ)["classification"], K.DENY)


if __name__ == "__main__":
    unittest.main()
