# SPDX-License-Identifier: MIT OR Apache-2.0
"""Measurement campaign plan for the periphyton, PFAS and gate studies: variables, limits, sizes, permissions.

Detection and reporting limits are quoted from published method documents where a source was found and are
otherwise marked as "to be declared". Sample sizes are computed from caller-declared variability; nothing here
assumes a site value. Permission records are a template and a validator only: no permission is assumed.
Tier A (assumed). Standard library only.
"""
import csv, json, math, os, sys, hashlib, datetime, unittest

Z975, Z80, Z90 = 1.959963984540054, 0.8416212335729143, 1.2815515655446004

VARIABLES = [
    {"variable": "PFAS in water", "needed_for": "balance closure, release triggers, gate", "matrix": "aqueous (inlet and outlet)", "method": "EPA Method 1633 (LC-MS/MS, isotope dilution)",
     "limit": "detection limits 0.4-10 ng/L across 40 analytes; report ng/L", "limit_status": "published range", "source": "EPA Method 1633 (2024) and EPA method overview"},
    {"variable": "PFAS in solids and biofilm", "needed_for": "biofilm mass, balance closure", "matrix": "solid, biosolid, sediment; report ng/g dry weight with percent solids",
     "method": "EPA Method 1633", "limit": "detection limits 0.5-2 ng/g across analytes", "limit_status": "published range; biofilm or periphyton matrix not named in the retrieved method text, so matrix suitability needs laboratory confirmation",
     "source": "EPA Method 1633 (2024) and EPA method overview"},
    {"variable": "Geosmin and 2-MIB", "needed_for": "odour and taste screening of periphyton", "matrix": "filtered water, 45 mL", "method": "SPME with GC/MS (USGS method; Standard Methods 6040 D)",
     "limit": "method detection limits 1.9 ng/L geosmin and 2.0 ng/L 2-MIB", "limit_status": "published single-laboratory values", "source": "USGS Open-File Report 02-337; Standard Methods 6040 D"},
    {"variable": "Chlorophyll a", "needed_for": "periphyton biomass proxy", "matrix": "water and benthic substrate extracts", "method": "EPA Method 445.0 (fluorescence)",
     "limit": "instrument detection limit 0.05 ug/L; single-laboratory estimate 0.11 ug/L; a state laboratory reporting limit 0.20 ug/L for water and benthic substrate",
     "limit_status": "published; the method was written for phytoplankton, benthic use follows a state procedure", "source": "EPA Method 445.0; Georgia EPD SOP"},
    {"variable": "Flow and velocity profile", "needed_for": "pulse triggers, shear, detachment", "matrix": "canal cross-section", "method": "to be declared (instrument and procedure)",
     "limit": "to be declared by the instrument specification and calibration record", "limit_status": "not established", "source": "none retrieved"},
    {"variable": "Bed shear stress and critical shear", "needed_for": "detachment model, gate", "matrix": "canal bed and wall", "method": "to be declared", "limit": "to be declared",
     "limit_status": "not established", "source": "none retrieved"},
    {"variable": "Biofilm mass, thickness, EPS, community", "needed_for": "mass balance, stabilization terms", "matrix": "scraped or cored biofilm", "method": "to be declared by the laboratory",
     "limit": "to be declared", "limit_status": "not established", "source": "none retrieved"},
    {"variable": "Suspended solids and turbidity", "needed_for": "risk score terms, particulate PFAS", "matrix": "water", "method": "to be declared", "limit": "to be declared",
     "limit_status": "not established", "source": "none retrieved"},
    {"variable": "Canal ownership and permission", "needed_for": "any field work", "matrix": "administrative record", "method": "written permission record (template below)", "limit": "not applicable",
     "limit_status": "no source on canal-operator access rules was found; each permission must come from the canal owner or operator", "source": "none retrieved"},
]
PERMISSION_FIELDS = ("canal_reach_id", "owner_or_operator", "permission_type", "scope_of_work", "valid_from", "valid_to", "contact_role", "safety_requirements", "data_sharing_terms")


def n_for_proportion(p, half_width, z=Z975):
    if not (0 < p < 1 and 0 < half_width < 1):
        raise ValueError("p and half_width must lie in (0, 1)")
    return math.ceil(z * z * p * (1 - p) / (half_width * half_width))


def n_for_mean_difference(sigma, delta, z_alpha=Z975, z_beta=Z80):
    if sigma <= 0 or delta <= 0:
        raise ValueError("sigma and delta must be positive")
    return math.ceil(2.0 * (z_alpha + z_beta) ** 2 * sigma ** 2 / delta ** 2)


def nondetect_probability(median_conc, geometric_sd, loq):
    if min(median_conc, loq) <= 0 or geometric_sd <= 1:
        raise ValueError("median and loq must be positive and geometric sd above 1")
    z = (math.log(loq) - math.log(median_conc)) / math.log(geometric_sd)
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def min_detectable_unaccounted_fraction(u_total_ng, expected_release_ng, k=2.0):
    if expected_release_ng <= 0 or u_total_ng < 0:
        raise ValueError("expected release must be positive and uncertainty non-negative")
    return k * u_total_ng / expected_release_ng


def calibration_events_needed(n_parameters, events_per_parameter=10):
    return n_parameters * events_per_parameter


def validate_permission(rec, today=None):
    problems = [f for f in PERMISSION_FIELDS if not str(rec.get(f, "")).strip()]
    try:
        a = datetime.date.fromisoformat(str(rec.get("valid_from", "")))
        b = datetime.date.fromisoformat(str(rec.get("valid_to", "")))
        if b < a:
            problems.append("valid_to_before_valid_from")
        t = today or datetime.date.today()
        if not (a <= t <= b):
            problems.append("not_valid_today")
    except ValueError:
        problems.append("dates_not_iso")
    return {"complete_and_current": not problems, "problems": problems}


def sufficiency(design, req):
    """design: dict with sites, events_per_site, paired_samples_per_event, loq_ng_l, expected_median_ng_l, geometric_sd,
    u_total_ng, expected_release_ng, closure_fraction_to_detect. req: dict with gate_rate_p, gate_half_width, model_parameters."""
    out = []
    n_gate = n_for_proportion(req["gate_rate_p"], req["gate_half_width"])
    total_events = design["sites"] * design["events_per_site"]
    out.append({"check": "corridor_cases_for_gate_rates", "needed": n_gate, "planned": total_events, "pass": total_events >= n_gate})
    need_cal = calibration_events_needed(req["model_parameters"])
    out.append({"check": "events_for_calibration_model", "needed": need_cal, "planned": total_events, "pass": total_events >= need_cal})
    out.append({"check": "sites_for_site_level_effects", "needed": req.get("min_sites", 5), "planned": design["sites"], "pass": design["sites"] >= req.get("min_sites", 5)})
    pnd = nondetect_probability(design["expected_median_ng_l"], design["geometric_sd"], design["loq_ng_l"])
    out.append({"check": "expected_non_detect_share_below_half", "needed": 0.5, "planned": pnd, "pass": pnd < 0.5})
    f = min_detectable_unaccounted_fraction(design["u_total_ng"], design["expected_release_ng"])
    out.append({"check": "closure_can_detect_missing_release_fraction", "needed": design["closure_fraction_to_detect"], "planned": f, "pass": f <= design["closure_fraction_to_detect"]})
    return out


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


def run(outdir, design=None, req=None, permission=None):
    os.makedirs(outdir, exist_ok=True)
    write_csv(os.path.join(outdir, "campaign_variables_and_limits.csv"), VARIABLES)
    write_csv(os.path.join(outdir, "permission_record_template.csv"), [{f: "" for f in PERMISSION_FIELDS}])
    manifest = {"tier": "A (assumed)", "variables_without_established_limit": [v["variable"] for v in VARIABLES if v["limit_status"].startswith("not established")]}
    if design and req:
        suff = sufficiency(design, req)
        write_csv(os.path.join(outdir, "campaign_sufficiency.csv"), suff)
        manifest["all_sufficiency_checks_pass"] = all(s["pass"] for s in suff)
    if permission is not None:
        manifest["permission_check"] = validate_permission(permission)
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    manifest["script_sha256"] = h.hexdigest()
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


class Tests(unittest.TestCase):
    def test_sample_size_formulas(self):
        self.assertEqual(n_for_proportion(0.3, 0.05), 323)
        self.assertEqual(n_for_mean_difference(1.0, 1.0), 16)
        with self.assertRaises(ValueError):
            n_for_proportion(0.0, 0.05)

    def test_nondetect_probability(self):
        self.assertAlmostEqual(nondetect_probability(5.0, 2.0, 5.0), 0.5)
        self.assertLess(nondetect_probability(50.0, 2.0, 5.0), 0.01)
        self.assertGreater(nondetect_probability(0.5, 2.0, 5.0), 0.99)

    def test_closure_detectability_and_permission_validation(self):
        self.assertAlmostEqual(min_detectable_unaccounted_fraction(1e9, 1e11), 0.02)
        ok = {f: "x" for f in PERMISSION_FIELDS}
        ok.update(valid_from="2026-01-01", valid_to="2026-12-31")
        self.assertTrue(validate_permission(ok, datetime.date(2026, 6, 1))["complete_and_current"])
        self.assertIn("not_valid_today", validate_permission(ok, datetime.date(2027, 1, 1))["problems"])
        bad = dict(ok, owner_or_operator="")
        self.assertIn("owner_or_operator", validate_permission(bad, datetime.date(2026, 6, 1))["problems"])
        self.assertIn("dates_not_iso", validate_permission(dict(ok, valid_from="tomorrow"))["problems"])

    def test_sufficiency_flags_a_small_design(self):
        req = dict(gate_rate_p=0.3, gate_half_width=0.05, model_parameters=9, min_sites=5)
        small = dict(sites=2, events_per_site=10, loq_ng_l=5.0, expected_median_ng_l=2.0, geometric_sd=2.0, u_total_ng=1e9, expected_release_ng=1e10, closure_fraction_to_detect=0.1)
        res = {r["check"]: r for r in sufficiency(small, req)}
        self.assertFalse(res["corridor_cases_for_gate_rates"]["pass"])
        self.assertFalse(res["sites_for_site_level_effects"]["pass"])
        self.assertFalse(res["expected_non_detect_share_below_half"]["pass"])
        self.assertFalse(res["closure_can_detect_missing_release_fraction"]["pass"])
        big = dict(small, sites=8, events_per_site=45, loq_ng_l=1.0, expected_median_ng_l=10.0, u_total_ng=1e8)
        self.assertTrue(all(r["pass"] for r in sufficiency(big, req)))

    def test_limits_without_a_source_are_not_filled_in(self):
        for v in VARIABLES:
            if v["source"] == "none retrieved":
                self.assertNotRegex(v["limit"], r"\d")
        self.assertEqual(len(VARIABLES), len({v["variable"] for v in VARIABLES}))

    def test_end_to_end_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        req = dict(gate_rate_p=0.3, gate_half_width=0.05, model_parameters=9)
        design = dict(sites=8, events_per_site=45, loq_ng_l=1.0, expected_median_ng_l=10.0, geometric_sd=2.0, u_total_ng=1e8, expected_release_ng=1e10, closure_fraction_to_detect=0.1)
        man = run(d, design, req, {f: "x" for f in PERMISSION_FIELDS})
        self.assertTrue(man["all_sufficiency_checks_pass"])
        self.assertFalse(man["permission_check"]["complete_and_current"])
        self.assertTrue(os.path.exists(d + "/campaign_variables_and_limits.csv"))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        unittest.main()
