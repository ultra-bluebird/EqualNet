# SPDX-License-Identifier: MIT OR Apache-2.0
"""Scale transfer map with a refusal rule for Cyboquatics parameters.

Parameters were established at reservoir and wetland scale. Each entry is typed: an identity (a conservation or unit
statement), a bounded law (valid inside a published input domain), a scale coefficient (depends on geometry, flow, fetch or
vegetation, so it is re-derived at a new scale), or a site threshold (re-derived at every new site, at any scale). Use at
a new scale or site is refused unless a complete re-derivation record exists for that exact parameter, scale and site.
The refusal rule is non-compensatory: one refused parameter refuses the whole transfer, and an empty or unknown request
is UNRESOLVED. A record raises a parameter to usable at tier A only; it is not a calibration claim. Standard library only.
"""
import unittest
import eco_noncompensatory_checks as K

SCALES = ("bench", "wetland_cell", "reach", "reservoir", "coastal_embayment", "open_ocean")
SOURCE_SCALES = ("wetland_cell", "reservoir")
RECORD_FIELDS = ("parameter", "target_scale", "site_id", "method", "evidence_ref", "derived_on", "reviewer_id")


def _p(cls, basis, label, per_site=False, domain=None):
    return {"class": cls, "basis": basis, "label": label, "per_site": per_site, "domain": domain or {}}


PARAMETERS = {
    "water_balance_identity": _p("identity", "conservation statement: storage change equals inflow minus outflow plus net precipitation over area minus seepage", "E"),
    "unit_conversions": _p("identity", "unit conversions, including the 0.408 factor for the Hargreaves-Samani radiation term", "E"),
    "mass_balance_closure_identity": _p("identity", "what enters a boundary equals what leaves plus change in storage", "D"),
    "dissolved_oxygen_saturation": _p("bounded_law", "Benson and Krause as adopted by USGS", "E", domain={"temperature_c": (0.0, 40.0), "salinity_ppt": (0.0, 40.0), "pressure_atm": (0.5, 1.1)}),
    "reference_et_penman_monteith": _p("bounded_law", "FAO-56 reference evapotranspiration equation; station representativeness is a separate site entry", "E"),
    "gas_transfer_k600_wind_relation": _p("scale_coefficient", "wind-to-k600 relations depend on fetch and water body; ocean constants were wrongly applied to sheltered water", "E"),
    "schmidt_normalisation_basis": _p("scale_coefficient", "normalisation basis (600 or 660) differs between fresh and sea water and must be declared", "D"),
    "kla_depth_scaling_under_stratification": _p("scale_coefficient", "depth scaling of volumetric transfer during stratification is an open item", "E"),
    "hydraulic_roughness_manning_n": _p("scale_coefficient", "roughness depends on channel, vegetation and flow depth", "D"),
    "crop_coefficient_kc": _p("scale_coefficient", "depends on cover type, density and growth stage", "D"),
    "stress_factor_ks": _p("scale_coefficient", "depends on water and salinity stress response of the cover", "D"),
    "advection_fraction_energy_budget": _p("scale_coefficient", "heat advected through inflow and outflow depends on body geometry and exchange", "D"),
    "storage_term_energy_budget": _p("scale_coefficient", "heat storage depends on depth and mixing; storage error was quantified by simulation", "E"),
    "hypsography_area_volume_curve": _p("scale_coefficient", "area-volume relation is specific to a basin", "E", per_site=True),
    "seepage_rate": _p("scale_coefficient", "depends on bed material and head", "D", per_site=True),
    "storm_load_hinge_threshold": _p("site_threshold", "rainfall hinge is a site property; an assumed value was rejected by changepoint analysis", "E", per_site=True),
    "heatwave_percentile_climatology": _p("site_threshold", "percentile baselines come from the local record", "E", per_site=True),
    "closure_noise_sigma_and_detection_limit": _p("site_threshold", "detection limit scales with sensor noise and window length at the site", "E", per_site=True),
    "resuspension_critical_shear": _p("site_threshold", "critical shear depends on sediment", "D", per_site=True),
    "corridor_limits": _p("site_threshold", "limits are declared and verified per parameter, scale and site", "D", per_site=True),
    "met_station_representativeness": _p("site_threshold", "a station represents a distance and terrain, not a scale", "D", per_site=True),
    "edna_sampling_conversion_factor": _p("site_threshold", "depends on filtered volume, elution and assay", "D", per_site=True),
    "satellite_chlorophyll_uncertainty_by_water_type": _p("site_threshold", "validation uncertainty depends on water type and product", "D", per_site=True),
}


def _record_class(rec, parameter, target, site):
    if not isinstance(rec, dict):
        return K.DENY, "no re-derivation record: refused until one exists"
    if rec.get("parameter") != parameter or rec.get("target_scale") != target or rec.get("site_id") != site or "*" in (rec.get("target_scale"), rec.get("site_id")):
        return K.DENY, "record is for a different parameter, scale or site"
    if any(not rec.get(f) for f in RECORD_FIELDS) or rec.get("calibrated") is not True or not (isinstance(rec.get("n_observations"), int) and rec["n_observations"] >= 1):
        return K.UNRESOLVED, "record is incomplete or not calibrated against observations"
    return K.ALLOW, "complete re-derivation record at this scale and site (tier A)"


def check_transfer(parameter, target_scale, site_id=None, record=None, inputs=None):
    if target_scale not in SCALES:
        return K.UNRESOLVED, "unknown scale"
    p = PARAMETERS.get(parameter)
    if p is None:
        return K.UNRESOLVED, "parameter is not in the map"
    if p["class"] == "identity":
        return K.ALLOW, "scale-free statement"
    if p["class"] == "bounded_law":
        if not p["domain"]:
            return K.ALLOW, "published equation; its inputs are governed by their own entries"
        if not inputs or any(k not in inputs for k in p["domain"]):
            return K.UNRESOLVED, "inputs needed to test the published domain are missing"
        for k, (lo, hi) in p["domain"].items():
            v = inputs[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
                return K.DENY, "input %s outside the published domain" % k
        return K.ALLOW, "inside the published domain"
    if not p["per_site"] and target_scale in SOURCE_SCALES:
        return K.ALLOW, "carried at the source scale (tier A)"
    return _record_class(record, parameter, target_scale, site_id)


def transfer_set(items):
    if not items:
        return {"classification": K.UNRESOLVED, "results": {}, "refused": [], "sends": False}
    res = {}
    for it in items:
        res[it["parameter"]] = check_transfer(it["parameter"], it["target_scale"], it.get("site_id"), it.get("record"), it.get("inputs"))
    cls = K.join_all(c for c, _ in res.values())
    return {"classification": cls, "results": res, "refused": sorted(k for k, (c, _) in res.items() if c == K.DENY), "sends": False}


def must_rederive(target_scale, new_site=False):
    out = []
    for k, p in PARAMETERS.items():
        if p["class"] in ("scale_coefficient", "site_threshold") and (p["per_site"] or target_scale not in SOURCE_SCALES):
            out.append(k)
    return out


def good_record(parameter, scale, site):
    return {"parameter": parameter, "target_scale": scale, "site_id": site, "method": "fit to observations", "evidence_ref": "EV-1", "derived_on": "2026-12-23",
            "reviewer_id": "R-1", "calibrated": True, "n_observations": 40}


class Tests(unittest.TestCase):
    def test_every_entry_has_a_basis_a_label_and_a_known_class(self):
        for k, p in PARAMETERS.items():
            self.assertTrue(p["basis"] and p["label"] in ("E", "D"), k)
            self.assertIn(p["class"], ("identity", "bounded_law", "scale_coefficient", "site_threshold"))

    def test_identities_transfer_and_bounded_laws_obey_their_domain(self):
        self.assertEqual(check_transfer("water_balance_identity", "open_ocean")[0], K.ALLOW)
        ok = {"temperature_c": 20.0, "salinity_ppt": 35.0, "pressure_atm": 1.0}
        self.assertEqual(check_transfer("dissolved_oxygen_saturation", "open_ocean", inputs=ok)[0], K.ALLOW)
        self.assertEqual(check_transfer("dissolved_oxygen_saturation", "open_ocean", inputs=dict(ok, salinity_ppt=50.0))[0], K.DENY)
        self.assertEqual(check_transfer("dissolved_oxygen_saturation", "open_ocean", inputs=dict(ok, pressure_atm=0.3))[0], K.DENY)
        self.assertEqual(check_transfer("dissolved_oxygen_saturation", "open_ocean")[0], K.UNRESOLVED)

    def test_scale_coefficients_are_refused_at_a_new_scale_without_a_matching_record(self):
        p = "gas_transfer_k600_wind_relation"
        self.assertEqual(check_transfer(p, "reservoir")[0], K.ALLOW)
        self.assertEqual(check_transfer(p, "open_ocean", "site1")[0], K.DENY)
        self.assertEqual(check_transfer(p, "open_ocean", "site1", good_record(p, "coastal_embayment", "site1"))[0], K.DENY)
        self.assertEqual(check_transfer(p, "open_ocean", "site1", good_record(p, "open_ocean", "site2"))[0], K.DENY)
        self.assertEqual(check_transfer(p, "open_ocean", "site1", good_record("manning", "open_ocean", "site1"))[0], K.DENY)
        self.assertEqual(check_transfer(p, "open_ocean", "site1", good_record(p, "open_ocean", "site1"))[0], K.ALLOW)
        bad = dict(good_record(p, "open_ocean", "site1"), calibrated=False)
        self.assertEqual(check_transfer(p, "open_ocean", "site1", bad)[0], K.UNRESOLVED)
        self.assertEqual(check_transfer(p, "open_ocean", "site1", dict(good_record(p, "open_ocean", "site1"), evidence_ref=""))[0], K.UNRESOLVED)
        self.assertEqual(check_transfer(p, "open_ocean", "*", good_record(p, "open_ocean", "*"))[0], K.DENY)

    def test_site_thresholds_need_a_record_even_at_the_source_scale(self):
        p = "storm_load_hinge_threshold"
        self.assertEqual(check_transfer(p, "reservoir", "new_site")[0], K.DENY)
        self.assertEqual(check_transfer(p, "reservoir", "new_site", good_record(p, "reservoir", "new_site"))[0], K.ALLOW)

    def test_unknown_parameter_or_scale_and_empty_requests_are_unresolved(self):
        self.assertEqual(check_transfer("mystery", "reservoir")[0], K.UNRESOLVED)
        self.assertEqual(check_transfer("seepage_rate", "ocean_floor")[0], K.UNRESOLVED)
        self.assertEqual(transfer_set([])["classification"], K.UNRESOLVED)

    def test_one_refused_parameter_refuses_the_whole_transfer(self):
        k = "gas_transfer_k600_wind_relation"
        items = [{"parameter": "water_balance_identity", "target_scale": "open_ocean"}, {"parameter": "unit_conversions", "target_scale": "open_ocean"},
                 {"parameter": k, "target_scale": "open_ocean", "site_id": "s"}]
        r = transfer_set(items)
        self.assertEqual(r["classification"], K.DENY)
        self.assertEqual(r["refused"], [k])
        items[2]["record"] = good_record(k, "open_ocean", "s")
        self.assertEqual(transfer_set(items)["classification"], K.ALLOW)
        self.assertFalse(r["sends"])

    def test_the_rederivation_lists_grow_with_scale_distance(self):
        res = must_rederive("reservoir")
        ocean = must_rederive("open_ocean")
        self.assertTrue(set(res) < set(ocean))
        self.assertIn("gas_transfer_k600_wind_relation", ocean)
        self.assertNotIn("gas_transfer_k600_wind_relation", res)
        self.assertIn("storm_load_hinge_threshold", res)
        for k in ocean:
            self.assertIn(PARAMETERS[k]["class"], ("scale_coefficient", "site_threshold"))

    def test_nothing_that_is_scale_free_needs_a_record(self):
        for k, p in PARAMETERS.items():
            if p["class"] in ("identity",):
                self.assertEqual(check_transfer(k, "open_ocean")[0], K.ALLOW)


if __name__ == "__main__":
    unittest.main()
