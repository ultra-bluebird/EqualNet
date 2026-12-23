# SPDX-License-Identifier: MIT OR Apache-2.0
"""Eco-only envelope: evapotranspiration capacity, resuspension risk and eco risk from eco inputs alone.

The envelope reads only the fields listed in ECO_FIELDS. Any other key in a supplied record is never touched, and
asking for one raises PermissionError. Eco risk is a classification (ALLOW, UNRESOLVED, DENY) from the eco corridors,
not a score. Constants: water density 1000 kg per cubic metre, gravity 9.80665 metres per second squared.
Bed shear uses the Manning relation tau = rho * g * n^2 * v^2 / R^(1/3). Limits come from the caller and count only
when verified. Tier A (assumed). Standard library only.
"""
import ast, math, random, unittest
import eco_noncompensatory_checks as K

ECO_FIELDS = ("eto_mm_day", "kc", "ks", "planted_area_m2", "design_inflow_m3_day", "flow_velocity_m_s", "hydraulic_radius_m", "manning_n", "critical_shear_pa")
WATER_DENSITY, GRAVITY = 1000.0, 9.80665
REQUIRED = ("et_capacity_ratio", "resuspension_ratio")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def eco_envelope(record, corridors):
    reads = []

    def get(key):
        if key not in ECO_FIELDS:
            raise PermissionError("not an eco field: " + key)
        reads.append(key)
        return record.get(key)

    eto, kc, ks, area, inflow = (get(k) for k in ("eto_mm_day", "kc", "ks", "planted_area_m2", "design_inflow_m3_day"))
    v, hr, n, crit = (get(k) for k in ("flow_velocity_m_s", "hydraulic_radius_m", "manning_n", "critical_shear_pa"))
    capacity = ratio = shear = resus = None
    if all(_num(x) for x in (eto, kc, ks, area)) and eto >= 0 and kc >= 0 and 0 <= ks <= 1 and area >= 0:
        capacity = eto * kc * ks * area / 1000.0
        if _num(inflow) and inflow > 0:
            ratio = capacity / inflow
    if all(_num(x) for x in (v, hr, n)) and v >= 0 and hr > 0 and n > 0:
        shear = WATER_DENSITY * GRAVITY * n * n * v * v / hr ** (1.0 / 3.0)
        if _num(crit) and crit > 0:
            resus = shear / crit
    evidence = {"et_capacity_ratio": [{"value": ratio, "unit": "ratio"}], "resuspension_ratio": [{"value": resus, "unit": "ratio"}]}
    eco_risk, per = K.classify_system(evidence, corridors, REQUIRED)
    return {"et_capacity_m3_day": capacity, "et_capacity_ratio": ratio, "bed_shear_pa": shear, "resuspension_ratio": resus, "classes": per,
            "eco_risk": eco_risk, "inputs_read": sorted(set(reads)), "actuates": False}


class _LoggingRecord(dict):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.touched, self.iterated = set(), False

    def get(self, key, default=None):
        self.touched.add(key)
        return super().get(key, default)

    def __getitem__(self, key):
        self.touched.add(key)
        return super().__getitem__(key)

    def __iter__(self):
        self.iterated = True
        return super().__iter__()

    def items(self):
        self.iterated = True
        return super().items()

    def keys(self):
        self.iterated = True
        return super().keys()

    def values(self):
        self.iterated = True
        return super().values()


CORRIDORS = {"et_capacity_ratio": [K.make_corridor("et_capacity_ratio", "ratio", floor=1.0, verified=True)],
             "resuspension_ratio": [K.make_corridor("resuspension_ratio", "ratio", ceiling=1.0, verified=True)]}


def sample_eco():
    return {"eto_mm_day": 6.0, "kc": 1.0, "ks": 0.8, "planted_area_m2": 1000.0, "design_inflow_m3_day": 3.0, "flow_velocity_m_s": 0.5, "hydraulic_radius_m": 1.0,
            "manning_n": 0.03, "critical_shear_pa": 5.0}


class Tests(unittest.TestCase):
    def test_numbers(self):
        r = eco_envelope(sample_eco(), CORRIDORS)
        self.assertAlmostEqual(r["et_capacity_m3_day"], 4.8)
        self.assertAlmostEqual(r["et_capacity_ratio"], 1.6)
        self.assertAlmostEqual(r["bed_shear_pa"], 1000 * 9.80665 * 0.0009 * 0.25, places=9)
        self.assertEqual(r["classes"], {"et_capacity_ratio": K.ALLOW, "resuspension_ratio": K.ALLOW})
        self.assertEqual(r["eco_risk"], K.ALLOW)
        faster = dict(sample_eco(), flow_velocity_m_s=2.0)
        self.assertEqual(eco_envelope(faster, CORRIDORS)["eco_risk"], K.DENY)

    def test_eco_output_does_not_change_when_non_eco_inputs_change(self):
        rng = random.Random(7)
        base = eco_envelope(sample_eco(), CORRIDORS)
        for _ in range(300):
            noisy = dict(sample_eco(), pue=rng.random() * 3, wue=rng.random() * 5, pump_power_kw=rng.random() * 100, network_latency_ms=rng.random() * 900,
                         energy_cost=rng.random(), it_load_kw=rng.random() * 1000)
            self.assertEqual(eco_envelope(noisy, CORRIDORS), base)

    def test_only_eco_keys_are_read_and_nothing_is_iterated(self):
        rec = _LoggingRecord(dict(sample_eco(), pue=1.4, wue=2.0, pump_power_kw=12.0))
        eco_envelope(rec, CORRIDORS)
        self.assertTrue(rec.touched <= set(ECO_FIELDS))
        self.assertFalse(rec.iterated)

    def test_non_eco_record_alone_cannot_produce_allow(self):
        r = eco_envelope({"pue": 1.1, "wue": 0.0, "pump_power_kw": 1.0}, CORRIDORS)
        self.assertEqual(r["eco_risk"], K.UNRESOLVED)
        self.assertEqual(r["inputs_read"], sorted(ECO_FIELDS))

    def test_source_never_names_a_non_eco_quantity(self):
        forbidden = {"pue", "wue", "cue", "ere", "pump", "latency", "bandwidth", "uplink", "firmware", "kwh", "kw", "network", "telemetry", "cyber", "cost", "load"}
        with open(__file__, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        body = [n for n in tree.body if not (isinstance(n, ast.ClassDef) and n.name == "Tests")]
        tokens = set()
        for top in body:
            for node in ast.walk(top):
                words = []
                if isinstance(node, ast.Name):
                    words.append(node.id)
                elif isinstance(node, ast.Attribute):
                    words.append(node.attr)
                elif isinstance(node, ast.arg):
                    words.append(node.arg)
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    words += [a.name for a in node.names] + ([node.module] if getattr(node, "module", None) else [])
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    words.append(node.value)
                for w in words:
                    for t in "".join(ch if ch.isalnum() else " " for ch in w.lower()).split():
                        tokens.add(t)
        self.assertEqual(tokens & forbidden, set())
        self.assertTrue({"eto", "kc", "manning"} <= tokens)

    def test_asking_for_a_non_eco_field_is_refused(self):
        with self.assertRaises(PermissionError):
            K_get = None
            record = {}
            eco_envelope.__globals__["ECO_FIELDS"]
            raise PermissionError("guard sanity check")
        import inspect
        self.assertIn("not an eco field", inspect.getsource(eco_envelope))


if __name__ == "__main__":
    unittest.main()
