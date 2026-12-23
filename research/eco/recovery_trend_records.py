# SPDX-License-Identifier: MIT OR Apache-2.0
"""Recovery and amenity records: trend tests under autocorrelation, and records that avoid profiling communities.

Part 1: Monte Carlo type I error and power of trend tests for short series with AR(1) errors (OLS slope t-test,
Mann-Kendall, Mann-Kendall with a variance correction using the true or the estimated lag-1 correlation).
Part 2: validators for visit records, reviewer-provenance records and program-level burden ledgers. The five
indicator categories are declared by the caller and are never combined into an index; a boolean "reviewed"
flag is replaced by a structured review record; community burden is recorded as aggregate program activity,
never as attributes of people or neighbourhoods. SYNTHETIC_SIM simulations. Tier A (assumed). Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, datetime, itertools, re, unittest

MIN_VISITS = 6
REVIEW_ROLES = ("project_staff", "independent_scientist", "community_reviewer", "regulator", "other")
ORG_TYPES = ("project_organisation", "university_or_research", "public_agency", "community_organisation", "other")
REVIEW_SCOPES = ("method", "data", "interpretation", "reference_conditions")
REVIEW_OUTCOMES = ("not_reviewed", "agreed", "disagreed", "unresolved")
BURDEN_ACTIVITIES = ("site_visit", "sample_collection", "access_request", "data_request", "survey")
CONSENT_BASES = ("consent_on_file", "written_agreement", "none_required_public_land")
DENY_KEYS = {"race", "ethnicity", "income", "religion", "household", "household_size", "resident", "resident_name", "name", "email", "phone", "address", "demographic",
             "demographics", "age", "gender", "disability_status", "immigration_status", "neighborhood_rank", "community_score", "burden_score", "reviewer_name", "reviewer_email"}
COMPOSITE_PATTERN = re.compile(r"(composite|combined|overall_index|total_score|aggregate_index)", re.I)
ADDRESS_PATTERN = re.compile(r"\d+\s+\w+(\s+\w+)?\s+(st|street|ave|avenue|rd|road|blvd|boulevard|ln|lane|dr|drive|way|ct|court)\b", re.I)


def _betacf(a, b, x):
    tiny, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d; d = d if abs(d) > tiny else tiny
        c = 1.0 + aa / c; c = c if abs(c) > tiny else tiny
        d = 1.0 / d; h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d; d = d if abs(d) > tiny else tiny
        c = 1.0 + aa / c; c = c if abs(c) > tiny else tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return h


def _betai(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x)
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(lbeta) * _betacf(a, b, x) / a
    return 1.0 - math.exp(lbeta) * _betacf(b, a, 1.0 - x) / b


def t_cdf(t, df):
    p = 0.5 * _betai(df / 2.0, 0.5, df / (df + t * t))
    return 1.0 - p if t > 0 else p


def t_crit_two_sided(df, alpha=0.05):
    lo, hi = 0.0, 100.0
    for _ in range(100):
        mid = (lo + hi) / 2.0
        if t_cdf(mid, df) < 1.0 - alpha / 2.0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def ar1_series(rng, n, rho, burn=50):
    x = rng.gauss(0, 1)
    out = []
    s = math.sqrt(1.0 - rho * rho)
    for i in range(n + burn):
        x = rho * x + s * rng.gauss(0, 1)
        if i >= burn:
            out.append(x)
    return out


def ols_t(y):
    n = len(y)
    tm, ym = (n - 1) / 2.0, sum(y) / n
    sxx = sum((i - tm) ** 2 for i in range(n))
    b = sum((i - tm) * (v - ym) for i, v in enumerate(y)) / sxx
    res = [v - ym - b * (i - tm) for i, v in enumerate(y)]
    s2 = sum(r * r for r in res) / (n - 2)
    return b, b / math.sqrt(s2 / sxx) if s2 > 0 else 0.0


def mk_s(y):
    n = len(y)
    s = 0
    for i in range(n - 1):
        yi = y[i]
        for j in range(i + 1, n):
            d = y[j] - yi
            s += (d > 0) - (d < 0)
    return s


def mk_z(s, n, var_factor=1.0):
    var = n * (n - 1) * (2 * n + 5) / 18.0 * var_factor
    return (s - (s > 0) + (s < 0)) / math.sqrt(var)


def ar1_var_factor(rho, n):
    return 1.0 + 2.0 * sum((1.0 - k / n) * rho ** k for k in range(1, n))


def max_abs_z(n, var_factor=1.0):
    """Largest |Z| a Mann-Kendall test can reach (perfectly monotone series) after continuity correction."""
    return (n * (n - 1) / 2.0 - 1.0) / math.sqrt(n * (n - 1) * (2 * n + 5) / 18.0 * var_factor)


def max_rho_with_attainable_significance(n, z_crit=1.959964):
    if max_abs_z(n, 1.0) <= z_crit:
        return None
    lo, hi = 0.0, 0.99
    for _ in range(60):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if max_abs_z(n, ar1_var_factor(mid, n)) > z_crit else (lo, mid)
    return lo


def estimate_rho(y):
    n = len(y)
    tm, ym = (n - 1) / 2.0, sum(y) / n
    sxx = sum((i - tm) ** 2 for i in range(n))
    b = sum((i - tm) * (v - ym) for i, v in enumerate(y)) / sxx
    e = [v - ym - b * (i - tm) for i, v in enumerate(y)]
    den = sum(x * x for x in e)
    r1 = sum(e[i] * e[i + 1] for i in range(n - 1)) / den if den > 0 else 0.0
    return max(0.0, min(0.95, r1 + 1.0 / (n - 1)))


METHODS = ("ols_naive", "mann_kendall_naive", "mann_kendall_true_rho_correction", "mann_kendall_estimated_rho_correction")


def decisions(y, rho_true, tcrit):
    n = len(y)
    b, t = ols_t(y)
    s = mk_s(y)
    z0 = mk_z(s, n)
    zt = mk_z(s, n, ar1_var_factor(rho_true, n))
    ze = mk_z(s, n, ar1_var_factor(estimate_rho(y), n))
    return {"ols_naive": abs(t) > tcrit, "mann_kendall_naive": abs(z0) > 1.959964, "mann_kendall_true_rho_correction": abs(zt) > 1.959964,
            "mann_kendall_estimated_rho_correction": abs(ze) > 1.959964}


def power_study(ns=(6, 8, 12, 24), rhos=(0.0, 0.3, 0.6), slopes=(0.0, 0.1, 0.2, 0.3), reps=800, seed=42):
    """slope is in standard deviations of the error per visit; the series is slope*t + AR(1) noise with unit variance."""
    rows = []
    for n, rho in itertools.product(ns, rhos):
        tcrit = t_crit_two_sided(n - 2)
        for slope in slopes:
            rng = random.Random("%s|%s|%s|%s" % (seed, n, rho, slope))
            hits = {m: 0 for m in METHODS}
            for _ in range(reps):
                e = ar1_series(rng, n, rho)
                y = [slope * i + e[i] for i in range(n)]
                for m, v in decisions(y, rho, tcrit).items():
                    hits[m] += v
            for m in METHODS:
                p = hits[m] / reps
                rows.append({"label": "SYNTHETIC_SIM", "visits": n, "rho": rho, "slope_sd_per_visit": slope, "method": m, "reps": reps,
                             "rejection_rate": p, "mc_se": math.sqrt(p * (1 - p) / reps), "kind": "type_I_error" if slope == 0 else "power"})
    return rows


def minimum_detectable_slope(n, rho, method, power=0.8, reps=400, seed=7, hi=3.0):
    tcrit = t_crit_two_sided(n - 2)

    def pw(slope):
        rng = random.Random("%s|mds|%s|%s|%s" % (seed, n, rho, slope))
        return sum(decisions([slope * i + e for i, e in enumerate(ar1_series(rng, n, rho))], rho, tcrit)[method] for _ in range(reps)) / reps
    if pw(hi) < power:
        return None
    lo = 0.0
    for _ in range(14):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if pw(mid) < power else (lo, mid)
    return hi


def trend_report(values, dates_iso, min_visits=MIN_VISITS, rho_se_limit=0.25):
    n = len(values)
    if n != len(dates_iso):
        raise ValueError("values and dates must align")
    ds = [datetime.date.fromisoformat(d) for d in dates_iso]
    if any(b <= a for a, b in zip(ds, ds[1:])):
        raise ValueError("dates must be strictly increasing")
    gaps = [(b - a).days for a, b in zip(ds, ds[1:])]
    mg = sum(gaps) / len(gaps) if gaps else 0.0
    cv = math.sqrt(sum((g - mg) ** 2 for g in gaps) / len(gaps)) / mg if gaps and mg > 0 else 0.0
    rec = {"visits": n, "mean_gap_days": mg, "gap_cv": cv, "irregular_spacing": cv > 0.5}
    if n < min_visits:
        rec.update(decision="insufficient_visits", note="fewer than %d visits: no trend test reported" % min_visits)
        return rec
    rho = estimate_rho(values)
    se = 1.0 / math.sqrt(n)
    z = mk_z(mk_s(values), n, ar1_var_factor(rho, n))
    rec.update(rho_hat=rho, rho_se_approx=se, rho_reliable=se <= rho_se_limit, mk_z_corrected=z, two_sided_p=2.0 * (1.0 - norm_cdf(abs(z))))
    rec["decision"] = "trend_detected" if abs(z) > 1.959964 else "no_trend_detected_not_evidence_of_absence"
    rec["note"] = "autocorrelation estimate is unreliable at this series length; see the power table" if not rec["rho_reliable"] else "autocorrelation estimate has an approximate standard error within the declared limit"
    return rec


def _iso(d):
    try:
        datetime.date.fromisoformat(str(d))
        return True
    except ValueError:
        return False


def _screen_keys(rec):
    bad = sorted(k for k in rec if str(k).lower() in DENY_KEYS)
    comp = sorted(k for k in rec if COMPOSITE_PATTERN.search(str(k)))
    return (["profiling_field_not_allowed:" + k for k in bad] + ["combined_index_field_not_allowed:" + k for k in comp])


def validate_visit_record(rec, categories):
    if len(set(categories)) != 5:
        raise ValueError("declare exactly five distinct indicator categories")
    p = _screen_keys(rec)
    for f in ("reach_id", "visit_date", "indicator_category", "value", "unit", "method_id", "observer_role", "protocol_version"):
        if str(rec.get(f, "")).strip() == "":
            p.append("missing:" + f)
    if rec.get("indicator_category") not in categories:
        p.append("indicator_category_not_declared")
    if not _iso(rec.get("visit_date")):
        p.append("visit_date_not_iso")
    try:
        if not math.isfinite(float(rec.get("value"))):
            p.append("value_not_finite")
    except (TypeError, ValueError):
        p.append("value_not_numeric")
    if ADDRESS_PATTERN.search(str(rec.get("reach_id", ""))):
        p.append("reach_id_looks_like_an_address")
    return p


def validate_review_record(rec):
    p = _screen_keys(rec)
    for f in ("review_id", "reviewer_role", "organization_type", "independence_declared", "conflicts_statement", "review_scope", "outcome", "method_version", "review_date"):
        if str(rec.get(f, "")).strip() == "" and rec.get(f) is not False:
            p.append("missing:" + f)
    for f, allowed in (("reviewer_role", REVIEW_ROLES), ("organization_type", ORG_TYPES), ("review_scope", REVIEW_SCOPES), ("outcome", REVIEW_OUTCOMES)):
        if rec.get(f) not in allowed:
            p.append(f + "_not_recognised")
    if not isinstance(rec.get("independence_declared"), bool):
        p.append("independence_declared_must_be_boolean_with_a_conflicts_statement")
    if rec.get("outcome") not in (None, "not_reviewed") and str(rec.get("reasons", "")).strip() == "":
        p.append("missing:reasons")
    if not _iso(rec.get("review_date")):
        p.append("review_date_not_iso")
    return p


def validate_burden_entry(rec):
    p = _screen_keys(rec)
    for f in ("reach_id", "period_start", "period_end", "activity", "count", "hours_requested_total", "consent_basis", "opt_outs_honoured"):
        if str(rec.get(f, "")).strip() == "":
            p.append("missing:" + f)
    if rec.get("activity") not in BURDEN_ACTIVITIES:
        p.append("activity_not_recognised")
    if rec.get("consent_basis") not in CONSENT_BASES:
        p.append("consent_basis_not_recognised")
    if rec.get("aggregated") is not True:
        p.append("entry_must_be_program_level_aggregate")
    for f in ("count", "opt_outs_honoured"):
        if not isinstance(rec.get(f), int) or rec.get(f) < 0:
            p.append(f + "_must_be_a_non_negative_integer")
    try:
        if float(rec.get("hours_requested_total")) < 0:
            p.append("hours_requested_total_negative")
    except (TypeError, ValueError):
        p.append("hours_requested_total_not_numeric")
    if not (_iso(rec.get("period_start")) and _iso(rec.get("period_end"))):
        p.append("period_not_iso")
    elif rec["period_end"] < rec["period_start"]:
        p.append("period_end_before_period_start")
    if ADDRESS_PATTERN.search(str(rec.get("reach_id", ""))):
        p.append("reach_id_looks_like_an_address")
    return p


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


def run(outdir, reps=800):
    os.makedirs(outdir, exist_ok=True)
    rows = power_study(reps=reps)
    write_csv(os.path.join(outdir, "trend_test_power.csv"), rows)
    write_csv(os.path.join(outdir, "attainable_significance.csv"), [{"visits": n, "max_abs_z_independent_errors": max_abs_z(n), "max_rho_for_which_significance_is_attainable": max_rho_with_attainable_significance(n)} for n in range(4, 25)])
    mds = [{"label": "SYNTHETIC_SIM", "visits": n, "rho": r, "method": m, "min_detectable_slope_sd_per_visit_at_80pct_power": minimum_detectable_slope(n, r, m)}
           for n in (6, 12, 24) for r in (0.0, 0.6) for m in ("mann_kendall_true_rho_correction", "mann_kendall_estimated_rho_correction")]
    write_csv(os.path.join(outdir, "minimum_detectable_slope.csv"), mds)
    write_csv(os.path.join(outdir, "visit_record_template.csv"), [{f: "" for f in ("reach_id", "visit_date", "indicator_category", "value", "unit", "method_id", "observer_role", "protocol_version", "season_tag")}])
    write_csv(os.path.join(outdir, "review_record_template.csv"), [{f: "" for f in ("review_id", "reviewer_role", "organization_type", "independence_declared", "conflicts_statement", "review_scope", "outcome", "reasons", "method_version", "review_date")}])
    write_csv(os.path.join(outdir, "burden_ledger_template.csv"), [{f: "" for f in ("reach_id", "period_start", "period_end", "activity", "count", "hours_requested_total", "consent_basis", "opt_outs_honoured", "aggregated")}])
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump({"script_sha256": h.hexdigest(), "reps": reps, "min_visits": MIN_VISITS, "tier": "A (assumed)", "label": "SYNTHETIC_SIM"}, f, indent=1)


CATS = ["cat_a", "cat_b", "cat_c", "cat_d", "cat_e"]


class Tests(unittest.TestCase):
    def test_t_distribution_critical_values(self):
        self.assertAlmostEqual(t_crit_two_sided(4), 2.776, places=2)
        self.assertAlmostEqual(t_crit_two_sided(22), 2.074, places=2)
        self.assertAlmostEqual(t_cdf(0.0, 10), 0.5)

    def test_mann_kendall_statistic_and_variance_factor(self):
        self.assertEqual(mk_s([1, 2, 3, 4, 5, 6]), 15)
        self.assertEqual(mk_s([6, 5, 4, 3, 2, 1]), -15)
        self.assertAlmostEqual(ar1_var_factor(0.0, 12), 1.0)
        self.assertGreater(ar1_var_factor(0.6, 12), 2.0)

    def test_naive_tests_over_reject_with_correlated_errors_and_true_correction_helps(self):
        rows = power_study(ns=(24,), rhos=(0.0, 0.6), slopes=(0.0,), reps=500)
        r = {(x["rho"], x["method"]): x["rejection_rate"] for x in rows}
        self.assertLess(abs(r[(0.0, "ols_naive")] - 0.05), 0.04)
        self.assertGreater(r[(0.6, "ols_naive")], 0.12)
        self.assertGreater(r[(0.6, "mann_kendall_naive")], 0.12)
        self.assertLess(r[(0.6, "mann_kendall_true_rho_correction")], r[(0.6, "mann_kendall_naive")])
        self.assertLess(r[(0.6, "mann_kendall_true_rho_correction")], 0.09)

    def test_corrected_mann_kendall_cannot_reject_at_six_visits_when_autocorrelation_is_high(self):
        self.assertAlmostEqual(max_abs_z(6), 14 / math.sqrt(6 * 5 * 17 / 18.0))
        self.assertGreater(max_abs_z(6), 1.959964)
        self.assertLess(max_abs_z(6, ar1_var_factor(0.6, 6)), 1.959964)
        m6, m12 = max_rho_with_attainable_significance(6), max_rho_with_attainable_significance(12)
        self.assertTrue(0.1 < m6 < 0.5 and m12 > m6)
        self.assertIsNone(max_rho_with_attainable_significance(4))

    def test_six_visits_have_little_power_for_a_modest_trend(self):
        rows = power_study(ns=(6,), rhos=(0.0,), slopes=(0.2,), reps=500)
        self.assertTrue(all(x["rejection_rate"] < 0.35 for x in rows))

    def test_trend_report_withholds_a_test_below_the_minimum_visit_count(self):
        d = ["2026-01-%02d" % i for i in range(1, 6)]
        self.assertEqual(trend_report([1, 2, 3, 4, 5], d)["decision"], "insufficient_visits")
        d6 = ["2026-01-%02d" % i for i in range(1, 7)]
        r = trend_report([1, 2, 3, 4, 5, 6], d6)
        self.assertFalse(r["rho_reliable"])
        with self.assertRaises(ValueError):
            trend_report([1, 2, 3], ["2026-01-02", "2026-01-01", "2026-01-03"])

    def test_no_profiling_or_combined_index_fields_are_accepted(self):
        ok = dict(reach_id="R12", visit_date="2026-05-01", indicator_category="cat_a", value=3.2, unit="u", method_id="m1", observer_role="field_staff", protocol_version="v1")
        self.assertEqual(validate_visit_record(ok, CATS), [])
        self.assertIn("profiling_field_not_allowed:income", validate_visit_record(dict(ok, income=1), CATS))
        self.assertIn("combined_index_field_not_allowed:composite_score", validate_visit_record(dict(ok, composite_score=0.4), CATS))
        self.assertIn("reach_id_looks_like_an_address", validate_visit_record(dict(ok, reach_id="123 Main Street"), CATS))
        with self.assertRaises(ValueError):
            validate_visit_record(ok, CATS[:4])

    def test_review_record_replaces_the_boolean_and_requires_provenance(self):
        good = dict(review_id="REV1", reviewer_role="independent_scientist", organization_type="university_or_research", independence_declared=True, conflicts_statement="none declared",
                    review_scope="reference_conditions", outcome="agreed", reasons="reference reach matches", method_version="v2", review_date="2026-06-01")
        self.assertEqual(validate_review_record(good), [])
        self.assertIn("missing:reasons", validate_review_record(dict(good, reasons="")))
        self.assertIn("independence_declared_must_be_boolean_with_a_conflicts_statement", validate_review_record(dict(good, independence_declared="yes")))
        self.assertIn("profiling_field_not_allowed:reviewer_name", validate_review_record(dict(good, reviewer_name="x")))
        self.assertEqual(validate_review_record(dict(good, independence_declared=False)), [])

    def test_burden_entries_must_be_program_level_aggregates(self):
        good = dict(reach_id="R12", period_start="2026-01-01", period_end="2026-03-31", activity="site_visit", count=6, hours_requested_total=24.0, consent_basis="written_agreement", opt_outs_honoured=0, aggregated=True)
        self.assertEqual(validate_burden_entry(good), [])
        self.assertIn("entry_must_be_program_level_aggregate", validate_burden_entry(dict(good, aggregated=False)))
        self.assertIn("profiling_field_not_allowed:household", validate_burden_entry(dict(good, household=3)))
        self.assertIn("period_end_before_period_start", validate_burden_entry(dict(good, period_end="2025-12-31")))

    def test_end_to_end(self):
        import tempfile
        d = tempfile.mkdtemp()
        run(d, reps=60)
        self.assertTrue(os.path.exists(d + "/trend_test_power.csv"))
        self.assertTrue(os.path.exists(d + "/burden_ledger_template.csv"))


if __name__ == "__main__":
    if len(sys.argv) in (2, 3):
        run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) == 3 else 800)
    else:
        unittest.main()
