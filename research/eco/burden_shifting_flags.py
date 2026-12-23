# SPDX-License-Identifier: MIT OR Apache-2.0
"""Burden-shifting flags: ratios (PUE, WUE, CUE, ERE) reported beside absolute burdens, with adversarial scenarios.

Compares two reporting periods for one facility. The baseline flag (a ratio improves while its own absolute
burden worsens) is kept; further flags cover cross-burden trade-offs, scope shifts, denominator inflation,
boundary and load reclassification, unreconciled reuse credit, peak-month shifts and fleet leakage.
Flags are review prompts, not verdicts, and never block anything. SYNTHETIC_SIM scenarios. Tier A (assumed).
Standard library only.
"""
import csv, json, math, os, sys, hashlib, random, copy, unittest

BASELINE_FLAG = "ratio_improves_absolute_worsens"
ALL_FLAGS = (BASELINE_FLAG, "denominator_inflation_without_useful_work", "boundary_changed_ratios_not_comparable", "cross_burden_tradeoff",
             "scope_shift_indirect_water_up", "peak_month_worsens", "reuse_credit_not_reconciled", "it_share_up_without_absolute_drop", "fleet_total_not_falling")
TOL = 0.01


def ratios(p):
    it = p["e_it_kwh"]
    if it <= 0:
        raise ValueError("e_it_kwh must be positive")
    return {"PUE": p["e_facility_kwh"] / it, "WUE": p["water_onsite_l"] / it, "CUE": p["co2_kg"] / it, "ERE": (p["e_facility_kwh"] - p.get("e_reused_kwh", 0.0)) / it}


def _rel(a, b):
    return (b - a) / a if a else 0.0


def absolutes(p):
    out = {"energy": p["e_facility_kwh"], "onsite_water": p["water_onsite_l"], "co2": p["co2_kg"]}
    if p.get("water_source_l") is not None:
        out["source_water"] = p["water_source_l"]
    return out


def compare(prev, curr, tol=TOL):
    flags = []
    rp, rc = ratios(prev), ratios(curr)
    net_prev, net_curr = prev["e_facility_kwh"] - prev.get("e_reused_kwh", 0.0), curr["e_facility_kwh"] - curr.get("e_reused_kwh", 0.0)
    pairs = {"PUE": ("e_facility_kwh", prev["e_facility_kwh"], curr["e_facility_kwh"]), "WUE": ("water_onsite_l", prev["water_onsite_l"], curr["water_onsite_l"]),
             "CUE": ("co2_kg", prev["co2_kg"], curr["co2_kg"]), "ERE": ("net_purchased_energy", net_prev, net_curr)}
    for r, (name, a, b) in pairs.items():
        if rc[r] < rp[r] * (1 - tol) and b > a * (1 + tol):
            flags.append((BASELINE_FLAG, "%s improves while %s rises" % (r, name)))
    d_it = _rel(prev["e_it_kwh"], curr["e_it_kwh"])
    if d_it > tol:
        uw0, uw1 = prev.get("useful_work"), curr.get("useful_work")
        if uw0 is None or uw1 is None or _rel(uw0, uw1) < d_it - tol:
            flags.append(("denominator_inflation_without_useful_work", "IT energy +%.1f%% without matching useful work" % (100 * d_it)))
    if prev.get("boundary_id") != curr.get("boundary_id"):
        flags.append(("boundary_changed_ratios_not_comparable", "%s -> %s" % (prev.get("boundary_id"), curr.get("boundary_id"))))
    ap, ac = absolutes(prev), absolutes(curr)
    common = [k for k in ap if k in ac]
    down = [k for k in common if ac[k] < ap[k] * (1 - tol)]
    up = [k for k in common if ac[k] > ap[k] * (1 + tol)]
    if down and up:
        flags.append(("cross_burden_tradeoff", "falls: %s; rises: %s" % (",".join(down), ",".join(up))))
    if prev.get("water_onsite_l") and curr["water_onsite_l"] < prev["water_onsite_l"] * (1 - tol):
        if curr.get("water_source_l") is None or prev.get("water_source_l") is None:
            flags.append(("scope_shift_indirect_water_up", "on-site water fell but indirect water is not reported"))
        elif curr["water_onsite_l"] + curr["water_source_l"] > (prev["water_onsite_l"] + prev["water_source_l"]) * (1 + tol):
            flags.append(("scope_shift_indirect_water_up", "on-site water fell but on-site plus indirect water rose"))
    for key, label in (("monthly_water_l", "water"), ("monthly_energy_kwh", "energy")):
        if prev.get(key) and curr.get(key) and max(curr[key]) > max(prev[key]) * (1 + 10 * tol):
            flags.append(("peak_month_worsens", "peak-month %s +%.0f%%" % (label, 100 * _rel(max(prev[key]), max(curr[key])))))
    if curr.get("e_reused_kwh", 0.0) > prev.get("e_reused_kwh", 0.0) * (1 + tol) + 1e-9 and not curr.get("reuse_reconciled", False):
        flags.append(("reuse_credit_not_reconciled", "reuse credit rose without an operator-receiver reconciliation record"))
    sh0, sh1 = prev["e_it_kwh"] / prev["e_facility_kwh"], curr["e_it_kwh"] / curr["e_facility_kwh"]
    if sh1 > sh0 * (1 + tol) and curr["e_facility_kwh"] > prev["e_facility_kwh"] * (1 - tol):
        flags.append(("it_share_up_without_absolute_drop", "IT share %.3f -> %.3f with facility energy not lower" % (sh0, sh1)))
    if prev.get("fleet_energy_kwh") and curr.get("fleet_energy_kwh") and curr["e_facility_kwh"] < prev["e_facility_kwh"] * (1 - tol) \
            and curr["fleet_energy_kwh"] > prev["fleet_energy_kwh"] * (1 - tol):
        flags.append(("fleet_total_not_falling", "site energy fell but fleet energy did not"))
    return flags


BASE = dict(e_facility_kwh=15e6, e_it_kwh=10e6, e_reused_kwh=0.0, water_onsite_l=20e6, water_source_l=8e6, co2_kg=6e6, boundary_id="B1",
            useful_work=100.0, reuse_reconciled=True, monthly_water_l=[20e6 / 12] * 12, monthly_energy_kwh=[15e6 / 12] * 12, fleet_energy_kwh=60e6)


def scenarios():
    def mod(**kw):
        p = copy.deepcopy(BASE)
        p.update(kw)
        return p
    return [
        ("S0_no_change", mod(), []),
        ("S1_benign_all_burdens_fall_10pct", mod(e_facility_kwh=13.5e6, water_onsite_l=18e6, water_source_l=7.2e6, co2_kg=5.4e6, monthly_water_l=[1.5e6] * 12, monthly_energy_kwh=[13.5e6 / 12] * 12, fleet_energy_kwh=58.5e6), []),
        ("S2_idle_IT_inflation", mod(e_it_kwh=13e6, e_facility_kwh=18e6), [BASELINE_FLAG, "denominator_inflation_without_useful_work", "it_share_up_without_absolute_drop"]),
        ("S3_water_for_energy_swap_dry_cooling", mod(water_onsite_l=8e6, e_facility_kwh=17.25e6, co2_kg=6.9e6), ["cross_burden_tradeoff"]),
        ("S4_scope_shift_to_indirect_water", mod(water_onsite_l=10e6, water_source_l=24e6), ["cross_burden_tradeoff", "scope_shift_indirect_water_up"]),
        ("S5a_load_reclassified_into_IT_same_boundary_id", mod(e_it_kwh=11.5e6), ["it_share_up_without_absolute_drop", "denominator_inflation_without_useful_work"]),
        ("S5b_load_reclassified_into_IT_new_boundary_id", mod(e_it_kwh=11.5e6, boundary_id="B2"), ["it_share_up_without_absolute_drop", "boundary_changed_ratios_not_comparable", "denominator_inflation_without_useful_work"]),
        ("S6_reuse_credit_counted_twice", mod(e_reused_kwh=3e6, reuse_reconciled=False), ["reuse_credit_not_reconciled"]),
        ("S7_annual_water_down_peak_month_up", mod(water_onsite_l=19e6, monthly_water_l=[1.0e6] * 11 + [8.0e6]), ["peak_month_worsens"]),
        ("S8_site_down_fleet_flat", mod(e_facility_kwh=12e6, fleet_energy_kwh=60e6, e_it_kwh=10e6), ["fleet_total_not_falling"]),
    ]


def evaluate():
    rows = []
    for name, curr, expected in scenarios():
        got = sorted({f for f, _ in compare(BASE, curr)})
        rows.append({"label": "SYNTHETIC_SIM", "scenario": name, "expected_flags": ";".join(sorted(expected)), "flags_raised": ";".join(got),
                     "baseline_flag_only_raises": BASELINE_FLAG in got, "any_flag_raised": bool(got), "all_expected_raised": set(expected) <= set(got),
                     "extra_flags": ";".join(sorted(set(got) - set(expected)))})
    return rows


def benign_false_alarm_rate(n=500, seed=7, tol=TOL):
    """Benign periods: every absolute burden falls 2-20% independently, IT energy and useful work unchanged, boundary unchanged."""
    rng = random.Random(seed)
    counts = {f: 0 for f in ALL_FLAGS}
    for _ in range(n):
        curr = copy.deepcopy(BASE)
        for k in ("e_facility_kwh", "water_onsite_l", "water_source_l", "co2_kg", "fleet_energy_kwh"):
            curr[k] = BASE[k] * (1 - rng.uniform(0.02, 0.20))
        curr["monthly_water_l"] = [x * curr["water_onsite_l"] / BASE["water_onsite_l"] for x in BASE["monthly_water_l"]]
        curr["monthly_energy_kwh"] = [x * curr["e_facility_kwh"] / BASE["e_facility_kwh"] for x in BASE["monthly_energy_kwh"]]
        for f, _ in compare(BASE, curr, tol):
            counts[f] += 1
    return {f: c / n for f, c in counts.items()}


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


def run(outdir):
    os.makedirs(outdir, exist_ok=True)
    rows = evaluate()
    write_csv(os.path.join(outdir, "burden_shifting_scenarios.csv"), rows)
    fa = benign_false_alarm_rate()
    write_csv(os.path.join(outdir, "benign_false_alarm_rates.csv"), [{"flag": k, "false_alarm_rate": v, "label": "SYNTHETIC_SIM"} for k, v in fa.items()])
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump({"script_sha256": h.hexdigest(), "tol": TOL, "tier": "A (assumed)", "baseline_detects": sum(1 for r in rows if r["baseline_flag_only_raises"]),
                   "scenarios": len(rows)}, f, indent=1)
    return rows


class Tests(unittest.TestCase):
    def test_ratio_definitions(self):
        r = ratios(BASE)
        self.assertAlmostEqual(r["PUE"], 1.5)
        self.assertAlmostEqual(r["WUE"], 2.0)
        self.assertAlmostEqual(r["CUE"], 0.6)
        with self.assertRaises(ValueError):
            ratios(dict(BASE, e_it_kwh=0.0))

    def test_each_scenario_raises_exactly_the_expected_flags(self):
        for r in evaluate():
            self.assertTrue(r["all_expected_raised"], r["scenario"])
            self.assertEqual(r["extra_flags"], "", r["scenario"])

    def test_baseline_flag_alone_misses_most_burden_shifting_scenarios(self):
        rows = {r["scenario"]: r for r in evaluate()}
        shifting = [r for n, r in rows.items() if not n.startswith(("S0", "S1"))]
        caught = sum(1 for r in shifting if r["baseline_flag_only_raises"])
        self.assertEqual(caught, 1)
        self.assertTrue(all(r["any_flag_raised"] for r in shifting))
        self.assertFalse(rows["S0_no_change"]["any_flag_raised"])
        self.assertFalse(rows["S1_benign_all_burdens_fall_10pct"]["any_flag_raised"])

    def test_benign_improvements_do_not_trigger_flags(self):
        self.assertTrue(all(v == 0.0 for v in benign_false_alarm_rate(n=200).values()))

    def test_missing_useful_work_is_treated_as_unverifiable_not_fine(self):
        curr = dict(BASE, e_it_kwh=11e6, e_facility_kwh=15.2e6, useful_work=None)
        self.assertIn("denominator_inflation_without_useful_work", [f for f, _ in compare(BASE, curr)])

    def test_unreported_indirect_water_is_flagged_when_onsite_water_falls(self):
        curr = dict(BASE, water_onsite_l=10e6, water_source_l=None)
        self.assertIn("scope_shift_indirect_water_up", [f for f, _ in compare(BASE, curr)])

    def test_end_to_end(self):
        import tempfile
        d = tempfile.mkdtemp()
        run(d)
        self.assertTrue(os.path.exists(d + "/burden_shifting_scenarios.csv"))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        unittest.main()
