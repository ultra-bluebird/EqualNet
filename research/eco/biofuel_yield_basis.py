# SPDX-License-Identifier: MIT OR Apache-2.0
"""Biofuel yield basis: feedstock-specific methane potential converted to energy per kg, with intervals.

Energy is the gross lower heating value of the methane in the biogas, per kg of volatile solids (VS), dry
solids (TS) or wet mass. It excludes conversion efficiency, process energy, losses and hazard weighting.
Solids fractions are NOT assumed: the caller must supply TS and VS/TS intervals measured for the material.
Substrates with no sourced methane potential return a status, not a number. Tier A (assumed).
Standard library only.
"""
import csv, json, math, os, sys, hashlib, unittest

LHV_CH4_KJ_PER_MOL = 802.3
MOLAR_VOLUME_L_STP = 22.414
LHV_CH4_MJ_PER_M3 = LHV_CH4_KJ_PER_MOL / MOLAR_VOLUME_L_STP

SOURCES = [
    {"key": "food_waste", "bmp_low": 350.0, "bmp_high": 550.0, "basis": "mL CH4 per g VS", "kind": "published range",
     "source": "Journal of Ecological Engineering 2026, 27(8), 342-355, Table 2 (food waste)", "median_reported": 429.0,
     "note": "2024 database median food waste 429 mL CH4/g VS as quoted in the same article"},
    {"key": "sewage_sludge", "bmp_low": 100.0, "bmp_high": 220.0, "basis": "mL CH4 per g VS", "kind": "published range",
     "source": "Journal of Ecological Engineering 2026, 27(8), 342-355, Table 2 (sewage sludge)", "median_reported": 144.5,
     "note": "median quoted for municipal sludge in a 2024 database"},
    {"key": "sewage_sludge_with_cosubstrate", "bmp_low": 200.0, "bmp_high": 520.0, "basis": "mL CH4 per g VS", "kind": "published range",
     "source": "Journal of Ecological Engineering 2026, 27(8), 342-355, Table 2", "median_reported": None, "note": "co-digestion; depends on the co-substrate"},
    {"key": "lignocellulosic", "bmp_low": 120.0, "bmp_high": 320.0, "basis": "mL CH4 per g VS", "kind": "published range",
     "source": "Journal of Ecological Engineering 2026, 27(8), 342-355, Table 2", "median_reported": None, "note": "limited by lignin; pretreatment may change it"},
    {"key": "agri_food_byproducts", "bmp_low": 250.0, "bmp_high": 500.0, "basis": "mL CH4 per g VS", "kind": "published range",
     "source": "Journal of Ecological Engineering 2026, 27(8), 342-355, Table 2", "median_reported": None, "note": "depends strongly on composition and processing"},
    {"key": "cattle_manure", "bmp_low": 110.0, "bmp_high": 540.0, "basis": "mL CH4 per g VS", "kind": "published range",
     "source": "Anaerobic Digestion for Producing Renewable Energy, review, 2021 (0.11-0.54 m3 CH4/kg VS)", "median_reported": None, "note": "converted: 1 m3/kg VS = 1000 mL/g VS"},
    {"key": "proxy_microalgae_nannochloropsis", "bmp_low": 300.0, "bmp_high": 350.0, "basis": "mL CH4 per g VS", "kind": "PROXY, not periphyton",
     "source": "Anaerobic Digestion for Producing Renewable Energy, review, 2021 (0.3-0.35 m3 CH4/kg VS)", "median_reported": None, "note": "cultured microalga"},
    {"key": "proxy_bloom_algae_with_swine_manure", "bmp_low": 48.2, "bmp_high": 212.7, "basis": "mL CH4 per g VS", "kind": "PROXY, not periphyton",
     "source": "BMP review presentation, 2016 (blue algae co-digested with swine manure)", "median_reported": None, "note": "bloom biomass, co-digestion"},
    {"key": "proxy_bloom_algae_with_granular_sludge", "bmp_low": 32.8, "bmp_high": 73.5, "basis": "mL CH4 per g VS", "kind": "PROXY, not periphyton",
     "source": "BMP review presentation, 2016 (blue algae inoculated with granular sludge)", "median_reported": None, "note": "bloom biomass"},
]
SOURCE_BY_KEY = {s["key"]: s for s in SOURCES}
NO_SOURCED_VALUE = ("periphyton_biomass", "canal_sediment_sludge", "grease_trap_fog")


def _check_interval(name, iv, lo, hi):
    if not (isinstance(iv, (tuple, list)) and len(iv) == 2 and lo < iv[0] <= iv[1] <= hi):
        raise ValueError(name + " must be an ordered interval inside (%g, %g]" % (lo, hi))


def methane_energy(key, ts_frac, vs_over_ts, lhv=LHV_CH4_MJ_PER_M3, bmp_override=None):
    """ts_frac: dry-solids mass fraction of the wet material; vs_over_ts: volatile fraction of dry solids; both (low, high)."""
    if key in NO_SOURCED_VALUE:
        return {"substrate": key, "status": "no_sourced_methane_potential", "mj_per_kg_wet": None}
    if key not in SOURCE_BY_KEY and bmp_override is None:
        raise ValueError("unknown substrate: " + key)
    _check_interval("ts_frac", ts_frac, 0.0, 1.0)
    _check_interval("vs_over_ts", vs_over_ts, 0.0, 1.0)
    if lhv <= 0:
        raise ValueError("lhv must be positive")
    src = SOURCE_BY_KEY.get(key)
    b_lo, b_hi = bmp_override if bmp_override is not None else (src["bmp_low"], src["bmp_high"])
    if not 0 < b_lo <= b_hi:
        raise ValueError("bmp interval must be ordered and positive")
    per_vs = (b_lo * 1e-3 * lhv, b_hi * 1e-3 * lhv)
    per_ts = (per_vs[0] * vs_over_ts[0], per_vs[1] * vs_over_ts[1])
    per_wet = (per_ts[0] * ts_frac[0], per_ts[1] * ts_frac[1])
    return {"substrate": key, "status": "ok", "basis_of_bmp": "mL CH4 per g VS", "kind": src["kind"] if src else "caller-supplied",
            "source": src["source"] if src else "caller-supplied", "mj_per_kg_vs_low": per_vs[0], "mj_per_kg_vs_high": per_vs[1],
            "mj_per_kg_dry_low": per_ts[0], "mj_per_kg_dry_high": per_ts[1], "mj_per_kg_wet_low": per_wet[0], "mj_per_kg_wet_high": per_wet[1],
            "ratio_flat_15_over_wet_high": 15.0 / per_wet[1], "ratio_flat_15_over_wet_low": 15.0 / per_wet[0],
            "excludes": "conversion efficiency, process energy, losses, hazard weighting; gross methane lower heating value only",
            "rectangular_interval_not_confidence_interval": True}


def required_vs_per_kg_wet(target_mj_per_kg_wet, bmp_ml_per_g_vs, lhv=LHV_CH4_MJ_PER_M3):
    return target_mj_per_kg_wet / (bmp_ml_per_g_vs * 1e-3 * lhv)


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


def run(outdir, material_csv=None):
    """material_csv columns: substrate, ts_low, ts_high, vs_over_ts_low, vs_over_ts_high (measured by the caller)."""
    os.makedirs(outdir, exist_ok=True)
    write_csv(os.path.join(outdir, "methane_potential_sources.csv"), SOURCES)
    rows = [{"check": "flat_15_mj_per_kg_vs_equivalent_bmp_ml_per_g", "value": 15.0 / LHV_CH4_MJ_PER_M3 * 1e3}]
    for b in (350.0, 429.0, 550.0, 144.5):
        rows.append({"check": "vs_fraction_of_wet_mass_needed_for_15_mj_per_kg_wet_at_bmp_%g" % b, "value": required_vs_per_kg_wet(15.0, b)})
    write_csv(os.path.join(outdir, "flat_15_consistency.csv"), rows)
    if material_csv:
        out = []
        with open(material_csv, newline="") as f:
            for r in csv.DictReader(f):
                out.append(methane_energy(r["substrate"], (float(r["ts_low"]), float(r["ts_high"])), (float(r["vs_over_ts_low"]), float(r["vs_over_ts_high"]))))
        write_csv(os.path.join(outdir, "methane_energy_per_material.csv"), out)
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump({"script_sha256": h.hexdigest(), "lhv_ch4_mj_per_m3": LHV_CH4_MJ_PER_M3, "lhv_basis": "802.3 kJ/mol over 22.414 L/mol (0 C, 1 atm); textbook constants, not retrieved",
                   "tier": "A (assumed)", "no_sourced_value_for": list(NO_SOURCED_VALUE)}, f, indent=1)


class Tests(unittest.TestCase):
    def test_lhv_constant_arithmetic(self):
        self.assertAlmostEqual(LHV_CH4_MJ_PER_M3, 35.79, delta=0.02)

    def test_food_waste_median_gives_about_15_mj_per_kg_vs(self):
        r = methane_energy("food_waste", (0.2, 0.3), (0.85, 0.95), bmp_override=(429.0, 429.0))
        self.assertAlmostEqual(r["mj_per_kg_vs_low"], 429e-3 * LHV_CH4_MJ_PER_M3, places=9)
        self.assertAlmostEqual(r["mj_per_kg_vs_low"], 15.35, delta=0.05)

    def test_wet_mass_energy_is_far_below_a_flat_15_for_declared_solids(self):
        r = methane_energy("food_waste", (0.2, 0.3), (0.85, 0.95))
        self.assertLess(r["mj_per_kg_wet_high"], 6.0)
        self.assertGreater(r["ratio_flat_15_over_wet_high"], 2.5)
        self.assertLessEqual(r["mj_per_kg_wet_low"], r["mj_per_kg_wet_high"])

    def test_sludge_is_lower_than_food_waste_on_the_same_solids(self):
        a = methane_energy("food_waste", (0.2, 0.2), (0.9, 0.9))
        b = methane_energy("sewage_sludge", (0.2, 0.2), (0.9, 0.9))
        self.assertGreater(a["mj_per_kg_wet_low"], b["mj_per_kg_wet_high"])

    def test_substrates_without_sourced_values_return_status_not_number(self):
        r = methane_energy("periphyton_biomass", (0.1, 0.2), (0.5, 0.7))
        self.assertEqual(r["status"], "no_sourced_methane_potential")
        self.assertIsNone(r["mj_per_kg_wet"])

    def test_required_vs_fraction_for_15_mj_wet_is_implausibly_high(self):
        self.assertGreater(required_vs_per_kg_wet(15.0, 550.0), 0.7)
        self.assertGreater(required_vs_per_kg_wet(15.0, 144.5), 1.0)

    def test_validation(self):
        with self.assertRaises(ValueError):
            methane_energy("food_waste", (0.3, 0.2), (0.8, 0.9))
        with self.assertRaises(ValueError):
            methane_energy("unknown_stuff", (0.2, 0.3), (0.8, 0.9))
        with self.assertRaises(ValueError):
            methane_energy("food_waste", (0.2, 0.3), (0.8, 1.2))

    def test_end_to_end_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        with open(d + "/m.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["substrate", "ts_low", "ts_high", "vs_over_ts_low", "vs_over_ts_high"])
            w.writerow(["food_waste", 0.2, 0.3, 0.85, 0.95])
            w.writerow(["periphyton_biomass", 0.1, 0.2, 0.5, 0.7])
        run(d + "/out", d + "/m.csv")
        self.assertTrue(os.path.exists(d + "/out/methane_energy_per_material.csv"))


if __name__ == "__main__":
    if len(sys.argv) in (2, 3):
        run(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
    else:
        unittest.main()
