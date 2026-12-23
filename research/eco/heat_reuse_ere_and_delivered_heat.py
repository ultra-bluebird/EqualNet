# SPDX-License-Identifier: MIT OR Apache-2.0
"""Heat-reuse boundary checks (ERE) and delivered-heat uncertainty with timing-offset sensitivity.

Part 1: ERE with a single reuse credit per physical heat flow. Operator and receiver reports are reconciled
and never added; reuse inside the control volume earns no credit. Part 2: standard uncertainty of
E = sum(m_dot * cp * (Tout - Tin) * dt) with random, common-mode, flow, cp and timing components.
All simulated inputs are labelled SYNTHETIC_SIM. Tier A (assumed). Standard library only.
"""
import csv, json, math, os, sys, hashlib, random, unittest

J_PER_KWH = 3.6e6


def ere(e_facility, e_it, e_reused):
    if e_it <= 0 or e_facility <= 0 or e_reused < 0 or e_reused > e_facility:
        raise ValueError("need e_it > 0, e_facility > 0 and 0 <= e_reused <= e_facility")
    return (e_facility - e_reused) / e_it


def identity_check(e_facility, e_it, e_reused, tol=1e-12):
    pue, erf = e_facility / e_it, e_reused / e_facility
    return abs(ere(e_facility, e_it, e_reused) - (1.0 - erf) * pue) <= tol


def reconcile_reuse(rec, k=2.0):
    """rec keys: crosses_boundary, operator_kwh, operator_u_kwh, receiver_kwh, receiver_u_kwh, receiver_meter_at
    ('after_boundary' or 'after_heat_pump'), receiver_hp_electric_kwh, loss_allowance_frac, claimed_total_kwh (optional)."""
    need = ("crosses_boundary", "operator_kwh", "operator_u_kwh", "receiver_kwh", "receiver_u_kwh", "receiver_meter_at", "loss_allowance_frac")
    miss = [n for n in need if n not in rec]
    if miss:
        raise ValueError("missing: " + ", ".join(miss))
    if min(rec["operator_kwh"], rec["receiver_kwh"], rec["operator_u_kwh"], rec["receiver_u_kwh"]) < 0 or not 0 <= rec["loss_allowance_frac"] < 1:
        raise ValueError("energies and uncertainties must be non-negative and loss allowance in [0, 1)")
    out = {"flags": []}
    if not rec["crosses_boundary"]:
        out.update(status="excluded_inside_boundary", credit_kwh=0.0, credit_u_kwh=0.0, credit_range_kwh=(0.0, 0.0))
        return out
    rx = rec["receiver_kwh"]
    if rec["receiver_meter_at"] == "after_heat_pump":
        hp = rec.get("receiver_hp_electric_kwh")
        if hp is None:
            out.update(status="unresolved_missing_heat_pump_energy", credit_kwh=0.0, credit_u_kwh=0.0, credit_range_kwh=(0.0, min(rec["operator_kwh"], rx)))
            out["flags"].append("receiver_meter_after_heat_pump_without_electric_input")
            return out
        rx = rx - hp
        out["flags"].append("heat_pump_electric_input_removed_from_receiver_figure")
    elif rec["receiver_meter_at"] != "after_boundary":
        raise ValueError("receiver_meter_at must be after_boundary or after_heat_pump")
    u = math.hypot(rec["operator_u_kwh"], rec["receiver_u_kwh"])
    op = rec["operator_kwh"]
    receiver_exceeds = rx > op + k * u
    loss_ok = (op - rx) <= rec["loss_allowance_frac"] * op + k * u
    if "claimed_total_kwh" in rec and abs(rec["claimed_total_kwh"] - (op + rx)) <= k * u and min(op, rx) > k * u:
        out["flags"].append("claimed_total_equals_operator_plus_receiver_double_count")
    if receiver_exceeds:
        out["flags"].append("receiver_reports_more_heat_than_operator_delivered")
    if not loss_ok:
        out["flags"].append("operator_receiver_gap_exceeds_loss_allowance")
    lo = min(op, rx)
    if receiver_exceeds or not loss_ok or "claimed_total_equals_operator_plus_receiver_double_count" in out["flags"]:
        out.update(status="inconsistent_reports", credit_kwh=0.0, credit_u_kwh=0.0, credit_range_kwh=(0.0, max(0.0, lo)))
    else:
        out.update(status="consistent", credit_kwh=max(0.0, lo), credit_u_kwh=rec["operator_u_kwh"] if op <= rx else rec["receiver_u_kwh"],
                   credit_range_kwh=(max(0.0, lo - k * u), min(op, rx + k * u)))
    return out


def ere_with_reconciliation(e_facility, e_it, rec):
    r = reconcile_reuse(rec)
    lo, hi = r["credit_range_kwh"]
    hi = min(hi, e_facility)
    r["ere_headline"] = ere(e_facility, e_it, min(r["credit_kwh"], e_facility))
    r["ere_best_case"] = ere(e_facility, e_it, hi)
    r["ere_no_credit"] = ere(e_facility, e_it, 0.0)
    return r


def delivered_energy_kwh(m, cp, t_in, t_out, dt_s, shift=0, lo=None, hi=None):
    n = len(m)
    lo = 0 if lo is None else lo
    hi = n if hi is None else hi
    return sum(m[i - shift] * cp * (t_out[i] - t_in[i]) * dt_s for i in range(lo, hi)) / J_PER_KWH


def uncertainty_budget(m, cp, t_in, t_out, dt_s, u_t_random_k, u_dt_common_k, u_flow_rel, u_cp_rel, max_shift, k=2.0):
    """u_t_random_k: independent per-sample standard uncertainty of each temperature reading (K).
    u_dt_common_k: standard uncertainty of the Tout-Tin offset, fully correlated over the period (K).
    max_shift: largest plausible timing offset between the flow series and the temperature series, in samples."""
    n = len(m)
    if not (len(t_in) == len(t_out) == n) or n <= 2 * max_shift + 1 or min(u_t_random_k, u_dt_common_k, u_flow_rel, u_cp_rel) < 0 or max_shift < 0:
        raise ValueError("series must align, be longer than the shift window, and uncertainties must be non-negative")
    lo, hi = max_shift, n - max_shift
    e0 = delivered_energy_kwh(m, cp, t_in, t_out, dt_s, 0, lo, hi)
    w = [m[i] * cp * dt_s / J_PER_KWH for i in range(lo, hi)]
    u_random = math.sqrt(sum(x * x for x in w) * 2.0) * u_t_random_k
    u_common = abs(sum(w)) * u_dt_common_k
    u_flow, u_cp = abs(e0) * u_flow_rel, abs(e0) * u_cp_rel
    u_base = math.sqrt(u_random ** 2 + u_common ** 2 + u_flow ** 2 + u_cp ** 2)
    shifts = list(range(-max_shift, max_shift + 1))
    es = [delivered_energy_kwh(m, cp, t_in, t_out, dt_s, s, lo, hi) for s in shifts]
    dev = max(abs(e - e0) for e in es)
    mean_e = sum(es) / len(es)
    u_timing_sd = math.sqrt(sum((e - mean_e) ** 2 for e in es) / len(es))
    u_timing = dev / math.sqrt(3.0)
    u_c = math.hypot(u_base, u_timing)
    return {"energy_kwh": e0, "u_random_kwh": u_random, "u_common_mode_kwh": u_common, "u_flow_kwh": u_flow, "u_cp_kwh": u_cp, "u_base_kwh": u_base,
            "energy_min_over_shifts_kwh": min(es), "energy_max_over_shifts_kwh": max(es), "energy_range_over_shifts_kwh": max(es) - min(es),
            "max_deviation_from_unshifted_kwh": dev, "u_timing_rectangular_kwh": u_timing, "u_timing_discrete_sd_kwh": u_timing_sd,
            "u_combined_with_timing_kwh": u_c, "k": k, "expanded_with_timing_kwh": k * u_c,
            "half_range_over_k_u_base": (max(es) - min(es)) / 2.0 / (k * u_base) if u_base > 0 else None,
            "timing_share_of_variance": u_timing ** 2 / (u_c ** 2) if u_c > 0 else 0.0,
            "half_range_exceeds_expanded_base": (max(es) - min(es)) / 2.0 > k * u_base,
            "rule": "timing enters as a rectangular Type B term: maximum deviation over the declared shift window divided by sqrt(3); the window must come from a clock-synchronisation record"}


def synthetic_loop(n=2000, dt_s=60.0, seed=1, correlated=True, noise_k=0.05):
    rng = random.Random(seed)
    m, ti, to = [], [], []
    for i in range(n):
        phase = 2 * math.pi * i / 240.0
        m.append(10.0 + (3.0 * math.sin(phase) if correlated else 0.0))
        dtk = 5.0 + (2.0 * math.sin(phase) if correlated else 0.0)
        ti.append(30.0 + rng.gauss(0, noise_k))
        to.append(30.0 + dtk + rng.gauss(0, noise_k))
    return m, 4186.0, ti, to, dt_s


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


def run(outdir, max_shifts=(0, 1, 2, 5, 10)):
    os.makedirs(outdir, exist_ok=True)
    rows = []
    for corr in (True, False):
        m, cp, ti, to, dt = synthetic_loop(correlated=corr)
        for s in max_shifts:
            r = uncertainty_budget(m, cp, ti, to, dt, 0.05, 0.05, 0.01, 0.005, s)
            rows.append(dict(label="SYNTHETIC_SIM", flow_and_delta_t_covary=corr, max_shift_samples=s, **{k: v for k, v in r.items() if k != "rule"}))
    write_csv(os.path.join(outdir, "timing_sensitivity.csv"), rows)
    ex = {"consistent": dict(crosses_boundary=True, operator_kwh=1000.0, operator_u_kwh=20.0, receiver_kwh=930.0, receiver_u_kwh=20.0, receiver_meter_at="after_boundary", loss_allowance_frac=0.1),
          "double_count": dict(crosses_boundary=True, operator_kwh=1000.0, operator_u_kwh=20.0, receiver_kwh=980.0, receiver_u_kwh=20.0, receiver_meter_at="after_boundary", loss_allowance_frac=0.1, claimed_total_kwh=1980.0),
          "inside_boundary": dict(crosses_boundary=False, operator_kwh=1000.0, operator_u_kwh=20.0, receiver_kwh=1000.0, receiver_u_kwh=20.0, receiver_meter_at="after_boundary", loss_allowance_frac=0.1)}
    out = []
    for name, rec in ex.items():
        r = ere_with_reconciliation(10000.0, 6000.0, rec)
        out.append(dict(label="SYNTHETIC_SIM", case=name, status=r["status"], flags=";".join(r["flags"]), credit_kwh=r["credit_kwh"],
                        ere_headline=r["ere_headline"], ere_best_case=r["ere_best_case"], ere_no_credit=r["ere_no_credit"]))
    write_csv(os.path.join(outdir, "reuse_reconciliation_examples.csv"), out)
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump({"script_sha256": h.hexdigest(), "tier": "A (assumed)", "label": "SYNTHETIC_SIM"}, f, indent=1)


class Tests(unittest.TestCase):
    def test_ere_formula_identity_and_validation(self):
        self.assertAlmostEqual(ere(150.0, 100.0, 30.0), 1.2)
        self.assertTrue(identity_check(150.0, 100.0, 30.0))
        with self.assertRaises(ValueError):
            ere(100.0, 100.0, 120.0)

    def test_inside_boundary_reuse_earns_nothing(self):
        r = reconcile_reuse(dict(crosses_boundary=False, operator_kwh=500.0, operator_u_kwh=5.0, receiver_kwh=500.0, receiver_u_kwh=5.0, receiver_meter_at="after_boundary", loss_allowance_frac=0.1))
        self.assertEqual(r["credit_kwh"], 0.0)

    def test_two_reports_of_one_flow_are_never_added(self):
        base = dict(crosses_boundary=True, operator_kwh=1000.0, operator_u_kwh=20.0, receiver_kwh=950.0, receiver_u_kwh=20.0, receiver_meter_at="after_boundary", loss_allowance_frac=0.1)
        r = reconcile_reuse(base)
        self.assertEqual(r["status"], "consistent")
        self.assertEqual(r["credit_kwh"], 950.0)
        d = reconcile_reuse(dict(base, claimed_total_kwh=1950.0))
        self.assertEqual(d["status"], "inconsistent_reports")
        self.assertEqual(d["credit_kwh"], 0.0)

    def test_receiver_exceeding_operator_or_large_gap_is_inconsistent(self):
        base = dict(crosses_boundary=True, operator_kwh=1000.0, operator_u_kwh=10.0, receiver_kwh=1200.0, receiver_u_kwh=10.0, receiver_meter_at="after_boundary", loss_allowance_frac=0.1)
        self.assertIn("receiver_reports_more_heat_than_operator_delivered", reconcile_reuse(base)["flags"])
        gap = reconcile_reuse(dict(base, receiver_kwh=600.0))
        self.assertIn("operator_receiver_gap_exceeds_loss_allowance", gap["flags"])

    def test_heat_pump_electric_input_is_removed_or_credit_withheld(self):
        base = dict(crosses_boundary=True, operator_kwh=1000.0, operator_u_kwh=20.0, receiver_kwh=1250.0, receiver_u_kwh=20.0, receiver_meter_at="after_heat_pump", loss_allowance_frac=0.1)
        self.assertEqual(reconcile_reuse(base)["status"], "unresolved_missing_heat_pump_energy")
        r = reconcile_reuse(dict(base, receiver_hp_electric_kwh=300.0))
        self.assertEqual(r["status"], "consistent")
        self.assertEqual(r["credit_kwh"], 950.0)

    def test_ere_is_ordered_across_headline_best_case_and_no_credit(self):
        r = ere_with_reconciliation(10000.0, 6000.0, dict(crosses_boundary=True, operator_kwh=1000.0, operator_u_kwh=20.0, receiver_kwh=930.0, receiver_u_kwh=20.0, receiver_meter_at="after_boundary", loss_allowance_frac=0.1))
        self.assertLessEqual(r["ere_best_case"], r["ere_headline"])
        self.assertLessEqual(r["ere_headline"], r["ere_no_credit"])

    def test_random_uncertainty_matches_monte_carlo(self):
        m, cp, ti, to, dt = synthetic_loop(n=600, noise_k=0.0)
        b = uncertainty_budget(m, cp, ti, to, dt, 0.1, 0.0, 0.0, 0.0, 0)
        rng = random.Random(3)
        es = []
        for _ in range(300):
            a = [x + rng.gauss(0, 0.1) for x in ti]
            c = [x + rng.gauss(0, 0.1) for x in to]
            es.append(delivered_energy_kwh(m, cp, a, c, dt))
        mu = sum(es) / len(es)
        sd = math.sqrt(sum((e - mu) ** 2 for e in es) / (len(es) - 1))
        self.assertAlmostEqual(b["u_random_kwh"] / sd, 1.0, delta=0.15)

    def test_timing_matters_only_when_flow_and_delta_t_covary(self):
        args = (0.05, 0.05, 0.01, 0.005)
        m, cp, ti, to, dt = synthetic_loop(correlated=False, noise_k=0.0)
        flat = uncertainty_budget(m, cp, ti, to, dt, *args, 10)
        self.assertAlmostEqual(flat["timing_share_of_variance"], 0.0, places=12)
        m, cp, ti, to, dt = synthetic_loop(correlated=True, noise_k=0.0)
        b0 = uncertainty_budget(m, cp, ti, to, dt, *args, 0)
        small = uncertainty_budget(m, cp, ti, to, dt, *args, 10)
        large = uncertainty_budget(m, cp, ti, to, dt, *args, 60)
        self.assertEqual(b0["u_timing_rectangular_kwh"], 0.0)
        self.assertGreater(small["timing_share_of_variance"], 0.0)
        self.assertGreater(large["timing_share_of_variance"], small["timing_share_of_variance"])
        self.assertFalse(small["half_range_exceeds_expanded_base"])
        self.assertGreater(large["timing_share_of_variance"], 0.5)
        self.assertGreater(large["energy_range_over_shifts_kwh"], 10 * small["energy_range_over_shifts_kwh"] / 2)

    def test_validation_and_end_to_end(self):
        m, cp, ti, to, dt = synthetic_loop(n=50)
        with self.assertRaises(ValueError):
            uncertainty_budget(m, cp, ti, to, dt, 0.1, 0.1, 0.0, 0.0, 30)
        import tempfile
        d = tempfile.mkdtemp()
        run(d)
        self.assertTrue(os.path.exists(d + "/timing_sensitivity.csv"))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        unittest.main()
