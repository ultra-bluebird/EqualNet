# SPDX-License-Identifier: MIT OR Apache-2.0
"""Data contract v2 validator: JSON Schema subset check, cross-field rules, feed adapter and record commitment.

Reads data_contract_v2.schema.json from the same folder. The structural checker implements only the keywords
the schema uses (type, const, enum, pattern, minimum, minLength, minItems, items, properties, required,
additionalProperties, $ref, format date-time). Cross-field rules cover timezone-aware timestamps, QA flag logic,
non-detects as censored (never zero), AI-forcing provenance and twin disagreement. The evidence-state names are
a parameter because the project's six names are not reproduced here. Tier A (assumed). Standard library only.
"""
import datetime, hashlib, json, math, os, re, sys, unittest
import evidence_bundle_v2 as EB

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_contract_v2.schema.json")
COORD_LIKE = re.compile(r"^-?\d+(\.\d+)?[_-]-?\d+(\.\d+)?$")


def load_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def _type_ok(v, t):
    if t == "object":
        return isinstance(v, dict)
    if t == "array":
        return isinstance(v, list)
    if t == "string":
        return isinstance(v, str)
    if t == "boolean":
        return isinstance(v, bool)
    if t == "null":
        return v is None
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    return False


def _parse_dt(s):
    try:
        d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return d if d.tzinfo is not None and d.utcoffset() is not None else None


def schema_errors(inst, sch, root, path="$"):
    if "$ref" in sch:
        node = root
        for part in sch["$ref"][2:].split("/"):
            node = node[part]
        return schema_errors(inst, node, root, path)
    errs = []
    if "const" in sch and inst != sch["const"]:
        errs.append("%s: must equal %r" % (path, sch["const"]))
    if "enum" in sch and inst not in sch["enum"]:
        errs.append("%s: not one of the allowed values" % path)
    t = sch.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_type_ok(inst, x) for x in types):
            return errs + ["%s: wrong type" % path]
    if isinstance(inst, str):
        if len(inst) < sch.get("minLength", 0):
            errs.append("%s: too short" % path)
        if "pattern" in sch and not re.search(sch["pattern"], inst):
            errs.append("%s: does not match pattern" % path)
        if sch.get("format") == "date-time" and _parse_dt(inst) is None:
            errs.append("%s: not a timezone-aware date-time" % path)
    if isinstance(inst, (int, float)) and not isinstance(inst, bool) and "minimum" in sch and inst < sch["minimum"]:
        errs.append("%s: below minimum" % path)
    if isinstance(inst, dict):
        for r in sch.get("required", []):
            if r not in inst:
                errs.append("%s: missing %s" % (path, r))
        props = sch.get("properties", {})
        for k, v in inst.items():
            if k in props:
                errs += schema_errors(v, props[k], root, path + "." + k)
            elif sch.get("additionalProperties") is False:
                errs.append("%s: unexpected property %s" % (path, k))
    if isinstance(inst, list):
        if len(inst) < sch.get("minItems", 0):
            errs.append("%s: too few items" % path)
        if "items" in sch:
            for i, v in enumerate(inst):
                errs += schema_errors(v, sch["items"], root, "%s[%d]" % (path, i))
    return errs


def cross_field_errors(rec, evidence_states, measured_state):
    e = []
    if rec.get("evidence_state") not in evidence_states:
        e.append("evidence_state is not one of the declared states")
    if COORD_LIKE.match(rec.get("fleet_unit_id", "")):
        e.append("fleet_unit_id looks like a coordinate pair")
    t_obs, t_rec = _parse_dt(rec.get("observed_at", "")), _parse_dt(rec.get("received_at", "")) if "received_at" in rec else None
    if t_obs and t_rec and t_obs > t_rec:
        e.append("observed_at is later than received_at")
    if rec.get("timezone_source") == "assumed" and not rec.get("timezone_note"):
        e.append("an assumed timezone needs a timezone_note")
    for i, m in enumerate(rec.get("measurements", [])):
        fl = m.get("qa_flags", [])
        if "ok" in fl and len(fl) > 1:
            e.append("measurement %d: ok cannot be combined with other flags" % i)
        if (m.get("value") is None) != ("missing" in fl):
            e.append("measurement %d: value is null exactly when the missing flag is present" % i)
        if m.get("unit") == "unspecified" and "unit_unverified" not in fl:
            e.append("measurement %d: unspecified unit needs the unit_unverified flag" % i)
    for i, b in enumerate(rec.get("biological_endpoints", [])):
        if b.get("censored"):
            if b.get("value") is not None or not b.get("detection_limit"):
                e.append("endpoint %d: a non-detect has a null value and a positive detection_limit (never zero)" % i)
        elif b.get("value") is None:
            e.append("endpoint %d: an uncensored endpoint needs a value" % i)
    unvalidated_ai = False
    for i, f in enumerate(rec.get("ai_forcing", [])):
        if f.get("evidence_state") not in evidence_states:
            e.append("forcing %d: evidence_state is not a declared state" % i)
        if f.get("is_ai_generated") and f.get("evidence_state") == measured_state:
            e.append("forcing %d: AI-generated forcing cannot carry the measured state" % i)
        if f.get("is_ai_generated") and not f.get("validation_record_id"):
            unvalidated_ai = True
    if unvalidated_ai and rec.get("evidence_state") == measured_state:
        e.append("a record driven by unvalidated AI forcing cannot carry the measured state")
    td = rec.get("twin_disagreement")
    if td and td.get("hold_state") == "hold" and not td.get("threshold_reference"):
        e.append("a hold decision needs a threshold_reference")
    return e


def validate(rec, evidence_states, measured_state, schema=None):
    schema = schema or load_schema()
    errs = schema_errors(rec, schema, schema)
    return errs if errs else cross_field_errors(rec, evidence_states, measured_state)


def record_commitment(rec):
    core = {"record_id": rec["record_id"], "feed_id": rec["feed_id"], "fleet_unit_id": rec["fleet_unit_id"], "observed_at": rec["observed_at"],
            "measurements": json.dumps(rec["measurements"], sort_keys=True, separators=(",", ":"), ensure_ascii=False)}
    return EB.leaf_hash(EB.encode_record(core)).hex()


AQUASENSE_COLUMNS = ("Cl_J3", "TURB_J3", "Cl_J7", "TURB_J7", "temperature", "humidity", "gas_resistance", "tds_value")


def rows_to_records(rows, feed_id, fleet_unit_id, evidence_state, assumed_offset=None, timestamp_column="timestamp", frozen_run=5, qa_method_version="adapter-1"):
    """Adapter for a feed shaped like the AquaSense-ICS real channels. Timestamps without an offset need assumed_offset ('+HH:MM')."""
    recs, history = [], {c: [] for c in AQUASENSE_COLUMNS}
    for r in rows:
        for c in AQUASENSE_COLUMNS:
            v = r.get(c)
            history[c].append(None if v in (None, "") or (isinstance(v, float) and math.isnan(v)) else float(v))
    frozen = {c: set() for c in AQUASENSE_COLUMNS}
    for c, vals in history.items():
        i = 0
        while i < len(vals):
            j = i
            while j + 1 < len(vals) and vals[j + 1] is not None and vals[j + 1] == vals[i]:
                j += 1
            if vals[i] is not None and j - i + 1 >= frozen_run:
                frozen[c].update(range(i, j + 1))
            i = j + 1
    for idx, r in enumerate(rows):
        ts = str(r[timestamp_column]).replace(" ", "T")
        aware = _parse_dt(ts) is not None
        if not aware:
            if assumed_offset is None:
                raise ValueError("timestamp has no offset; supply assumed_offset to record it as an assumption")
            ts = ts + assumed_offset
        ms = []
        for c in AQUASENSE_COLUMNS:
            v = history[c][idx]
            flags = []
            if v is None:
                flags.append("missing")
            if idx in frozen[c]:
                flags.append("frozen")
            unit = "uncalibrated_scaled_voltage" if c == "tds_value" else "unspecified"
            if c == "tds_value":
                flags.append("uncalibrated")
            if unit == "unspecified":
                flags.append("unit_unverified")
            ms.append({"variable": c, "value": v, "unit": unit, "qa_flags": flags or ["ok"]})
        rec = {"contract_version": "2.0.0", "record_id": hashlib.sha256((feed_id + ts).encode()).hexdigest()[:32], "feed_id": feed_id, "fleet_unit_id": fleet_unit_id,
               "observed_at": ts, "timezone_source": "declared_by_operator" if aware else "assumed", "measurements": ms, "evidence_state": evidence_state,
               "claim_tier": "A", "qa_method_version": qa_method_version}
        if not aware:
            rec["timezone_note"] = "source timestamps carry no offset; the offset %s was assumed by the adapter caller" % assumed_offset
        rec["commitment_sha256"] = record_commitment(rec)
        recs.append(rec)
    return recs


STATES = ["S_measured", "S_modeled", "S_s3", "S_s4", "S_s5", "S_s6"]
MEASURED = "S_measured"


def good_record():
    return {"contract_version": "2.0.0", "record_id": "rec-0000001", "feed_id": "feed-a", "fleet_unit_id": "unit-017", "observed_at": "2026-12-23T12:00:00-07:00",
            "received_at": "2026-12-23T12:00:05-07:00", "timezone_source": "device_offset", "evidence_state": "S_modeled", "claim_tier": "A", "qa_method_version": "qa-1",
            "measurements": [{"variable": "do_mg_l", "value": 7.9, "unit": "mg/L", "qa_flags": ["ok"]}, {"variable": "turbidity", "value": None, "unit": "NTU", "qa_flags": ["missing"]}],
            "twin_disagreement": {"twin_model_id": "twin-1", "twin_model_version": "1.0", "statistic": "window_mean_z", "window_samples": 60, "value": 1.2, "hold_state": "allow", "sigma_basis": "declared"},
            "ai_forcing": [{"forcing_id": "f1", "model_name": "weather-model", "model_version": "3", "run_id": "r9", "initialised_at": "2026-12-23T00:00:00Z", "lead_time_hours": 12.0,
                            "is_ai_generated": True, "evidence_state": "S_modeled", "validation_record_id": None, "commitment_sha256": "a" * 64}],
            "biological_endpoints": [{"endpoint_type": "geosmin", "analyte_or_taxon": "geosmin", "matrix": "water", "value": None, "unit": "ng/L", "censored": True, "detection_limit": 1.9,
                                      "method_id": "m1", "sample_id": "smp-001", "replicate": 1}]}


class Tests(unittest.TestCase):
    def test_good_record_validates_and_commitment_is_stable(self):
        r = good_record()
        self.assertEqual(validate(r, STATES, MEASURED), [])
        self.assertEqual(record_commitment(r), record_commitment(json.loads(json.dumps(r))))
        r2 = good_record()
        r2["measurements"][0]["value"] = 7.8
        self.assertNotEqual(record_commitment(r), record_commitment(r2))

    def test_structural_violations_are_caught(self):
        for mutate in (lambda r: r.pop("fleet_unit_id"), lambda r: r.update(extra="x"), lambda r: r.update(observed_at="2026-12-23T12:00:00"),
                       lambda r: r.update(claim_tier="B"), lambda r: r["measurements"].clear(), lambda r: r["measurements"][0].update(qa_flags=["bogus"]),
                       lambda r: r["twin_disagreement"].update(window_samples=0), lambda r: r["biological_endpoints"][0].update(replicate=0)):
            r = good_record()
            mutate(r)
            self.assertTrue(validate(r, STATES, MEASURED), mutate)

    def test_cross_field_rules(self):
        cases = {
            "null value without missing": lambda r: r["measurements"][0].update(value=None),
            "missing with a value": lambda r: r["measurements"][1].update(value=1.0),
            "ok mixed with another flag": lambda r: r["measurements"][0].update(qa_flags=["ok", "frozen"]),
            "unspecified unit unflagged": lambda r: r["measurements"][0].update(unit="unspecified"),
            "non-detect recorded as zero": lambda r: r["biological_endpoints"][0].update(value=0.0),
            "non-detect without a limit": lambda r: r["biological_endpoints"][0].update(detection_limit=0.0),
            "ai forcing marked measured": lambda r: r["ai_forcing"][0].update(evidence_state=MEASURED),
            "unvalidated ai forcing under a measured record": lambda r: r.update(evidence_state=MEASURED),
            "unknown evidence state": lambda r: r.update(evidence_state="Certified"),
            "assumed timezone without note": lambda r: r.update(timezone_source="assumed"),
            "observed after received": lambda r: r.update(observed_at="2026-12-23T12:01:00-07:00"),
            "hold without threshold": lambda r: r["twin_disagreement"].update(hold_state="hold"),
            "coordinate-like unit id": lambda r: r.update(fleet_unit_id="33.45_-112.07"),
        }
        for name, mutate in cases.items():
            r = good_record()
            mutate(r)
            self.assertTrue(validate(r, STATES, MEASURED), name)

    def test_agrees_with_a_reference_validator_on_structural_cases(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        schema = load_schema()
        ref = jsonschema.Draft202012Validator(schema)
        muts = [lambda r: None, lambda r: r.pop("record_id"), lambda r: r.update(extra=1), lambda r: r.update(claim_tier="B"), lambda r: r.update(observed_at="2026-12-23T12:00:00"),
                lambda r: r["measurements"][0].update(value="x"), lambda r: r["twin_disagreement"].update(statistic="other"), lambda r: r["measurements"].append({"variable": "v"}),
                lambda r: r["ai_forcing"][0].update(lead_time_hours=-1), lambda r: r.update(fleet_unit_id="a b")]
        for m in muts:
            r = good_record()
            m(r)
            self.assertEqual(bool(schema_errors(r, schema, schema)), not ref.is_valid(r))

    def test_feed_adapter_requires_an_offset_and_flags_unverified_units_missing_and_frozen_values(self):
        rows = [{"timestamp": "2025-05-19 12:39:%02d" % s, "Cl_J3": 1.0, "TURB_J3": 5.0 if s < 6 else 6.0, "Cl_J7": 2.0, "TURB_J7": 3.0, "temperature": 30.0, "humidity": 20.0,
                 "gas_resistance": 1000.0, "tds_value": 0.4} for s in range(8)]
        rows[2]["Cl_J7"] = float("nan")
        with self.assertRaises(ValueError):
            rows_to_records(rows, "aquasense-like", "unit-001", "S_measured")
        recs = rows_to_records(rows, "aquasense-like", "unit-001", "S_measured", assumed_offset="-07:00")
        for r in recs:
            self.assertEqual(validate(r, STATES, MEASURED), [])
        self.assertEqual(recs[0]["timezone_source"], "assumed")
        flags = {m["variable"]: m["qa_flags"] for m in recs[2]["measurements"]}
        self.assertIn("missing", flags["Cl_J7"])
        self.assertIn("frozen", flags["TURB_J3"])
        self.assertIn("unit_unverified", flags["Cl_J3"])
        self.assertIn("uncalibrated", flags["tds_value"])

    def test_record_commitments_feed_an_evidence_bundle(self):
        recs = [good_record() for _ in range(3)]
        for i, r in enumerate(recs):
            r["record_id"] = "rec-000000%d" % i
        leaves = [bytes.fromhex(record_commitment(r)) for r in recs]
        self.assertEqual(len(EB.merkle_root(leaves)), 32)


if __name__ == "__main__":
    unittest.main()
