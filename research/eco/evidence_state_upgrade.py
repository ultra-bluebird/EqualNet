# SPDX-License-Identifier: MIT OR Apache-2.0
"""Evidence-state upgrade conditions: when model output may be treated as better than Modeled.

Eight written conditions U1-U8, each checked from declared numbers, each with a concrete counterexample built by a
small simulation: a case in which every other condition passes and only that one fails. Passing all eight makes a
case ELIGIBLE FOR HUMAN REVIEW; it never upgrades a state or lifts the tier cap by itself. The project's six state
names and its tiers above A are not reproduced here, so the state names are parameters. SYNTHETIC_SIM counterexamples.
Tier A (assumed). Standard library only.
"""
import datetime, hashlib, json, math, random, sys, unittest

CONDITIONS = (
    ("U1", "calibration_residuals_within_tolerance", "Bias and RMSE against the calibration measurements are within declared tolerances."),
    ("U2", "independent_out_of_sample_validation", "Validation uses measurements disjoint from calibration, at least a declared minimum count, with RMSE within tolerance."),
    ("U3", "inside_calibrated_domain", "Every application input lies inside the range the model was calibrated on."),
    ("U4", "pinned_provenance", "Model, forcing and data commitments recompute to the declared hashes and the ledger is consistent."),
    ("U5", "forcing_not_weaker_than_target", "Every forcing input is itself validated against measurements; an unvalidated (for example AI-generated) forcing caps the output at Modeled."),
    ("U6", "decision_margin_exceeds_uncertainty", "The distance from the decision threshold exceeds the expanded uncertainty."),
    ("U7", "independent_review_recorded", "A reviewer independent of the model's authors has a recorded review."),
    ("U8", "validation_not_expired", "The validation is younger than the declared maximum age."),
)


def commit(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def evaluate(case):
    c, v = case["calibration"], case["validation"]
    res = {}
    res["U1"] = abs(c["bias"]) <= c["bias_tolerance"] and c["rmse"] <= c["tolerance"]
    res["U2"] = (not set(c["ids"]) & set(v["ids"])) and v["n"] >= v["min_n"] and v["rmse"] <= v["tolerance"]
    dom = case["domain"]
    res["U3"] = all(k in dom["calibrated"] and dom["calibrated"][k][0] <= lo and hi <= dom["calibrated"][k][1] for k, (lo, hi) in dom["applied"].items())
    p = case["provenance"]
    res["U4"] = p["declared"] == p["recomputed"] and p["ledger_consistent"] is True
    res["U5"] = all(f["validated"] for f in case["forcing"])
    d = case["decision"]
    res["U6"] = abs(d["predicted"] - d["threshold"]) > d["expanded_uncertainty"]
    res["U7"] = bool(case["review"]["independent"]) and bool(case["review"].get("record_id"))
    a = case["age"]
    days = (datetime.date.fromisoformat(a["evaluated_on"]) - datetime.date.fromisoformat(a["validated_on"])).days
    res["U8"] = 0 <= days <= a["max_age_days"]
    return res


def decide(case, modeled_state="Modeled", next_state="(next state named by the project)"):
    res = evaluate(case)
    failed = [k for k, ok in res.items() if not ok]
    return {"conditions": res, "failed": failed, "eligible_for_human_review": not failed, "state": modeled_state if failed else "eligible_for_human_review:" + next_state,
            "claim_tier": "A", "tier_cap_lift": "requires a separate human review record; never automatic", "actuates": False}


def _solve(a, b):
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for i in range(n):
        piv = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[piv] = m[piv], m[i]
        for r in range(n):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def polyfit(xs, ys, deg):
    A = [[sum(x ** (i + j) for x in xs) for j in range(deg + 1)] for i in range(deg + 1)]
    return _solve(A, [sum(y * x ** i for x, y in zip(xs, ys)) for i in range(deg + 1)])


def polyval(c, x):
    return sum(ci * x ** i for i, ci in enumerate(c))


def rmse(c, xs, ys):
    return math.sqrt(sum((polyval(c, x) - y) ** 2 for x, y in zip(xs, ys)) / len(xs))


def base_case():
    model = {"name": "model", "params": [1, 2, 3]}
    forcing = {"source": "station", "version": 1}
    data = {"set": "d1"}
    prov = {"model": commit(model), "forcing": commit(forcing), "data": commit(data)}
    return {"calibration": {"rmse": 0.10, "bias": 0.02, "tolerance": 0.30, "bias_tolerance": 0.10, "ids": list(range(0, 40))},
            "validation": {"rmse": 0.12, "n": 30, "min_n": 20, "tolerance": 0.30, "ids": list(range(100, 130))},
            "domain": {"calibrated": {"wind_m_s": (0.0, 6.0)}, "applied": {"wind_m_s": (0.5, 5.5)}},
            "provenance": {"declared": dict(prov), "recomputed": dict(prov), "ledger_consistent": True},
            "forcing": [{"id": "station_met", "validated": True}],
            "decision": {"predicted": 4.2, "threshold": 5.0, "expanded_uncertainty": 0.4},
            "review": {"independent": True, "record_id": "REV-1"},
            "age": {"validated_on": "2026-06-01", "evaluated_on": "2026-12-23", "max_age_days": 365}}


def counterexample(cid, seed=3):
    """Return (case, numbers): a case in which every condition except cid passes, with the numbers behind the failure."""
    case, rng, nums = base_case(), random.Random(seed), {}
    if cid == "U1":
        case["calibration"].update(rmse=0.55, bias=0.80)
        nums = {"note": "a consistently biased model can validate 'consistently badly' out of sample too"}
    elif cid == "U2":
        xs = [0.5 * i for i in range(8)]
        truth = lambda x: math.sin(x)
        ys = [truth(x) + rng.gauss(0, 0.25) for x in xs]
        coef = polyfit(xs, ys, 7)
        vx = [0.25 + 0.5 * i for i in range(7)] + [0.1, 3.45]
        vy = [truth(x) + rng.gauss(0, 0.25) for x in vx]
        nums = {"in_sample_rmse": rmse(coef, xs, ys), "out_of_sample_rmse": rmse(coef, vx, vy)}
        case["calibration"].update(rmse=nums["in_sample_rmse"], bias=0.0)
        case["validation"].update(ids=list(range(0, 40)), rmse=0.12)
        nums["validation_ids_overlap_calibration"] = True
    elif cid == "U3":
        a, b = 0.20, 0.05
        truth = lambda u: a * u + b * u * u
        us = [0.25 * i for i in range(0, 21)]
        coef = polyfit(us, [truth(u) for u in us], 1)
        nums = {"error_inside_domain": max(abs(polyval(coef, u) - truth(u)) for u in us), "error_at_12": abs(polyval(coef, 12.0) - truth(12.0))}
        case["domain"]["applied"] = {"wind_m_s": (3.0, 12.0)}
    elif cid == "U4":
        case["provenance"]["recomputed"]["forcing"] = commit({"source": "station", "version": 2})
        nums = {"same_version_label_different_hash": True}
    elif cid == "U5":
        case["forcing"] = [{"id": "ai_forecast", "validated": False}]
        sens, bias = 0.8, 1.5
        nums = {"forcing_bias": bias, "sensitivity": sens, "propagated_output_error": sens * bias, "tolerance": 0.30}
    elif cid == "U6":
        case["decision"].update(predicted=4.9, threshold=5.0, expanded_uncertainty=0.6)
        nums = {"distance_to_threshold": 0.1, "expanded_uncertainty": 0.6}
    elif cid == "U7":
        case["review"] = {"independent": False, "record_id": "SELF-1"}
        nums = {"reviewer_is_model_author": True}
    elif cid == "U8":
        case["age"].update(validated_on="2025-06-01", max_age_days=365)
        drift_per_year, years = 0.5, (datetime.date(2026, 12, 23) - datetime.date(2025, 6, 1)).days / 365.25
        nums = {"assumed_drift_bias": drift_per_year * years, "tolerance": 0.30, "days_since_validation": (datetime.date(2026, 12, 23) - datetime.date(2025, 6, 1)).days}
    else:
        raise ValueError("unknown condition")
    return case, nums


class Tests(unittest.TestCase):
    def test_base_case_passes_every_condition_but_is_only_eligible_for_review(self):
        d = decide(base_case())
        self.assertTrue(d["eligible_for_human_review"])
        self.assertEqual(d["claim_tier"], "A")
        self.assertFalse(d["actuates"])
        self.assertIn("never automatic", d["tier_cap_lift"])

    def test_each_counterexample_fails_exactly_its_own_condition(self):
        for cid, _, _ in CONDITIONS:
            case, nums = counterexample(cid)
            d = decide(case)
            self.assertEqual(d["failed"], [cid], (cid, nums))
            self.assertEqual(d["state"], "Modeled")

    def test_the_numbers_behind_the_counterexamples(self):
        _, n2 = counterexample("U2")
        self.assertLess(n2["in_sample_rmse"], 1e-6)
        self.assertGreater(n2["out_of_sample_rmse"], 0.30)
        _, n3 = counterexample("U3")
        self.assertLess(n3["error_inside_domain"], 0.25)
        self.assertGreater(n3["error_at_12"], 2.0)
        _, n5 = counterexample("U5")
        self.assertGreater(n5["propagated_output_error"], n5["tolerance"])
        _, n8 = counterexample("U8")
        self.assertGreater(n8["assumed_drift_bias"], n8["tolerance"])

    def test_boundaries_are_inclusive_where_stated_and_exclusive_for_margins(self):
        c = base_case()
        c["calibration"].update(rmse=0.30, bias=0.10)
        self.assertTrue(evaluate(c)["U1"])
        c["decision"].update(predicted=4.5, threshold=5.0, expanded_uncertainty=0.5)
        self.assertFalse(evaluate(c)["U6"])
        c = base_case()
        c["age"].update(validated_on="2025-12-23", evaluated_on="2026-12-23", max_age_days=365)
        self.assertTrue(evaluate(c)["U8"])
        c["age"].update(evaluated_on="2025-12-01")
        self.assertFalse(evaluate(c)["U8"])

    def test_passing_all_conditions_still_leaves_the_tier_at_a(self):
        d = decide(base_case(), next_state="X")
        self.assertEqual(d["claim_tier"], "A")
        self.assertTrue(d["state"].startswith("eligible_for_human_review"))

    def test_unknown_condition_is_rejected(self):
        with self.assertRaises(ValueError):
            counterexample("U9")


if __name__ == "__main__":
    unittest.main()
