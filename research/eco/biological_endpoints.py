# SPDX-License-Identifier: MIT OR Apache-2.0
"""Biological endpoints as two-sided corridor variables: eDNA and satellite chlorophyll.

Each endpoint becomes a value interval that carries its detection limit and its sampling uncertainty, then goes through
the corridor classification (floor and ceiling, ALLOW, UNRESOLVED, DENY). A non-detect is the interval from zero to the
limit of detection, never zero. A detection below the limit of quantification is the interval from zero to that limit.
With fewer than two field replicates the sampling uncertainty is unknown and the interval is withheld. A satellite value
needs a declared validation record and relative uncertainty for the water type; with neither it is withheld. Nothing is
combined across endpoints. Tier A (assumed). Standard library only.
"""
import math, unittest
import eco_noncompensatory_checks as K

T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228}
BAD_SATELLITE_FLAGS = {"cloud", "glint", "land_adjacent", "saturated", "atmospheric_correction_failed"}


def t95(df):
    return T95.get(df) if df <= 10 else 1.96


def assay_gate(efficiency, r_squared, lod_copies_per_reaction, loq_copies_per_reaction):
    """Profile of a fully optimized assay as quoted for CSA W219:23. Any failure leaves the assay unresolved, not rejected."""
    f = []
    if not 0.8 <= efficiency <= 1.1:
        f.append("amplification efficiency outside 0.8 to 1.1")
    if r_squared < 0.95:
        f.append("standard curve R squared below 0.95")
    if not lod_copies_per_reaction < 10:
        f.append("limit of detection not below 10 copies per reaction")
    if not loq_copies_per_reaction <= 20:
        f.append("limit of quantification above 20 copies per reaction")
    return f


def _pcr(r, lod, loq):
    if r is None:
        return (0.0, lod)
    if r == "detected_below_loq":
        return (0.0, loq)
    if isinstance(r, (int, float)) and not isinstance(r, bool) and r >= loq:
        return (float(r), float(r))
    raise ValueError("a quantified result must be at or above the limit of quantification")


def edna_interval(field_replicates, lod, loq, copies_per_litre_per_reaction_copy):
    if not (0 < lod <= loq) or copies_per_litre_per_reaction_copy <= 0:
        raise ValueError("need 0 < LOD <= LOQ and a positive conversion factor")
    if not field_replicates or any(not rep for rep in field_replicates):
        return {"interval": None, "notes": ["no replicate results"]}
    lows, highs, detects, total = [], [], 0, 0
    for rep in field_replicates:
        iv = [_pcr(r, lod, loq) for r in rep]
        detects += sum(1 for r in rep if r is not None)
        total += len(rep)
        lows.append(sum(a for a, _ in iv) / len(iv))
        highs.append(sum(b for _, b in iv) / len(iv))
    n = len(field_replicates)
    base = {"field_replicates": n, "pcr_replicates": total, "pcr_detections": detects}
    if n < 2:
        return dict(base, interval=None, notes=["one field replicate: sampling uncertainty is unknown"])
    mids = [(a + b) / 2 for a, b in zip(lows, highs)]
    mm = sum(mids) / n
    hw = t95(n - 1) * math.sqrt(sum((x - mm) ** 2 for x in mids) / (n - 1)) / math.sqrt(n)
    f = copies_per_litre_per_reaction_copy
    return dict(base, interval=(max(0.0, sum(lows) / n - hw) * f, (sum(highs) / n + hw) * f), notes=[])


def satellite_interval(value, rel_u, validation_ref, flags=(), k=2.0):
    if value is None or rel_u is None or not validation_ref or set(flags) & BAD_SATELLITE_FLAGS:
        return None
    if value < 0 or rel_u < 0:
        raise ValueError("value and uncertainty must be non-negative")
    return (max(0.0, value * (1 - k * rel_u)), value * (1 + k * rel_u))


def classify_endpoint(interval, unit, corridor):
    return K.classify_value({"value": interval, "unit": unit}, corridor)


def nondetect_adequacy(corridor, lod_concentration):
    fl, ce = corridor.get("floor"), corridor.get("ceiling")
    return {"non_detect_can_show_inside_range": (ce is None or lod_concentration <= ce) and (fl is None or fl <= 0),
            "non_detect_can_show_below_floor": fl is not None and lod_concentration < fl}


class Tests(unittest.TestCase):
    def test_non_detects_are_censored_intervals_never_zero(self):
        r = edna_interval([[None, None, None], [None, None, None]], lod=3.0, loq=10.0, copies_per_litre_per_reaction_copy=100.0)
        self.assertEqual(r["interval"], (0.0, 300.0))
        self.assertEqual(r["pcr_detections"], 0)

    def test_one_field_replicate_withholds_the_interval(self):
        r = edna_interval([[None, 25.0, 30.0]], 3.0, 10.0, 1.0)
        self.assertIsNone(r["interval"])
        self.assertEqual(classify_endpoint(r["interval"], "copies/L", K.make_corridor("t", "copies/L", ceiling=1000.0, verified=True)), K.UNRESOLVED)

    def test_sampling_variation_widens_the_interval(self):
        tight = edna_interval([[100.0, 100.0], [101.0, 101.0], [99.0, 99.0]], 3.0, 10.0, 1.0)["interval"]
        wide = edna_interval([[100.0, 100.0], [200.0, 200.0], [20.0, 20.0]], 3.0, 10.0, 1.0)["interval"]
        self.assertGreater(wide[1] - wide[0], 10 * (tight[1] - tight[0]))

    def test_below_loq_detections_stay_intervals(self):
        r = edna_interval([[5.0 if False else "detected_below_loq", None], [None, None]], 3.0, 10.0, 1.0)
        self.assertEqual(r["pcr_detections"], 1)
        self.assertEqual(r["interval"][0], 0.0)
        self.assertGreater(r["interval"][1], 0.0)
        with self.assertRaises(ValueError):
            edna_interval([[5.0], [5.0]], 3.0, 10.0, 1.0)

    def test_two_sided_corridor_uses_the_limit_of_detection(self):
        ceiling = K.make_corridor("t", "copies/L", ceiling=500.0, verified=True)
        nd_low = edna_interval([[None, None], [None, None]], 3.0, 10.0, 100.0)["interval"]
        self.assertEqual(classify_endpoint(nd_low, "copies/L", ceiling), K.ALLOW)
        nd_high = edna_interval([[None, None], [None, None]], 8.0, 10.0, 100.0)["interval"]
        self.assertEqual(classify_endpoint(nd_high, "copies/L", ceiling), K.UNRESOLVED)
        both = K.make_corridor("t", "copies/L", floor=50.0, ceiling=500.0, verified=True)
        nd_tiny = edna_interval([[None, None], [None, None]], 3.0, 10.0, 10.0)["interval"]
        self.assertEqual(classify_endpoint(nd_low, "copies/L", both), K.UNRESOLVED)
        self.assertEqual(classify_endpoint(nd_tiny, "copies/L", both), K.DENY)
        self.assertEqual(classify_endpoint(nd_high, "copies/L", both), K.UNRESOLVED)
        self.assertEqual(classify_endpoint((100.0, 300.0), "copies/L", both), K.ALLOW)
        self.assertEqual(classify_endpoint((100.0, 600.0), "copies/L", both), K.UNRESOLVED)
        self.assertEqual(classify_endpoint((600.0, 900.0), "copies/L", both), K.DENY)
        self.assertEqual(classify_endpoint((100.0, 300.0), "ng/L", both), K.UNRESOLVED)

    def test_detection_limit_adequacy(self):
        c = K.make_corridor("t", "copies/L", floor=50.0, ceiling=500.0, verified=True)
        self.assertFalse(nondetect_adequacy(c, 300.0)["non_detect_can_show_inside_range"])
        self.assertTrue(nondetect_adequacy(c, 30.0)["non_detect_can_show_below_floor"])
        self.assertFalse(nondetect_adequacy(c, 60.0)["non_detect_can_show_below_floor"])
        self.assertTrue(nondetect_adequacy(K.make_corridor("t", "u", ceiling=5.0, verified=True), 4.0)["non_detect_can_show_inside_range"])

    def test_satellite_values_need_declared_uncertainty_and_clean_flags(self):
        self.assertIsNone(satellite_interval(12.0, None, "VAL-1"))
        self.assertIsNone(satellite_interval(12.0, 0.3, ""))
        self.assertIsNone(satellite_interval(12.0, 0.3, "VAL-1", ["cloud"]))
        iv = satellite_interval(12.0, 0.3, "VAL-1", ["ok"])
        self.assertAlmostEqual(iv[0], 4.8)
        self.assertAlmostEqual(iv[1], 19.2)
        c = K.make_corridor("chl", "ug/L", floor=2.0, ceiling=25.0, verified=True)
        self.assertEqual(classify_endpoint(iv, "ug/L", c), K.ALLOW)
        self.assertEqual(classify_endpoint(satellite_interval(30.0, 0.3, "VAL-1"), "ug/L", c), K.UNRESOLVED)
        self.assertEqual(classify_endpoint(satellite_interval(50.0, 0.3, "VAL-1"), "ug/L", c), K.UNRESOLVED)
        self.assertEqual(classify_endpoint(satellite_interval(100.0, 0.3, "VAL-1"), "ug/L", c), K.DENY)
        self.assertEqual(satellite_interval(1.0, 0.8, "V")[0], 0.0)

    def test_assay_gate(self):
        self.assertEqual(assay_gate(0.95, 0.99, 5.0, 15.0), [])
        self.assertEqual(len(assay_gate(0.7, 0.90, 12.0, 25.0)), 4)

    def test_endpoints_are_classified_separately_never_combined(self):
        c = K.make_corridor("t", "copies/L", floor=50.0, ceiling=500.0, verified=True)
        a = classify_endpoint((100.0, 300.0), "copies/L", c)
        b = classify_endpoint((600.0, 900.0), "copies/L", c)
        self.assertEqual((a, b), (K.ALLOW, K.DENY))
        self.assertEqual(K.join_all([a, b]), K.DENY)


if __name__ == "__main__":
    unittest.main()
