# SPDX-License-Identifier: MIT OR Apache-2.0
"""Closure fault classification, fleet aggregation and twin-disagreement Hold, by simulation.

Everything simulated is labelled SYNTHETIC_SIM. Outputs are labels only (allow, hold, unresolved):
nothing here actuates, controls or authorizes any equipment. Tier A (assumed).
Builds on aquasense_closure_replay.py, aquasense_replay_sensitivity.py and
aquasense_detection_limits.py (same folder). Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, unittest
import aquasense_closure_replay as R
import aquasense_replay_sensitivity as S
import aquasense_detection_limits as D

CFG5 = dict(seed=42, W=200, dt=1.0, lmax=8, skew_lags=[1, 2, 5], spike_sizes=[5, 10], leak_sizes=[0.05, 0.1, 0.25, 0.5, 1.0],
            sigma_v=0.5, sigma_qm=0.2, q_sd=2.0, q_phi=0.95, null_trials=500, trials=150, alpha=0.01,
            fleet_sizes=[4, 16, 64], fleet_deltas=[1, 2, 3, 4, 5, 6], fleet_trials=1000, cancel_fractions=[0.0, 0.5, 1.0],
            weak_weight=0.1, masking_delta=4.0,
            twin_windows=[20, 60, 180], twin_lambdas=[0.05, 0.1], twin_phis=[0.0, 0.7], twin_ramps=[0.5, 1, 2, 4],
            twin_steps=[1, 2, 4], twin_len=1500, twin_onset=500, twin_arl0=1000, twin_trials=40, twin_null_len=20000,
            release_n=20, release_ratio=0.8, cusum_k=0.5, fleet_twin_sizes=[1, 4, 16], fleet_twin_len=3000, fleet_twin_trials=20)
CLASSES = ("clean", "clock_skew", "spike", "leak")


def pearson(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    sa = sum((x - ma) ** 2 for x in a)
    sb = sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(sa * sb) if sa > 0 and sb > 0 else 0.0


def sim_window(rng, cfg, fault=None):
    W, lm, dt = cfg["W"], cfg["lmax"], cfg["dt"]
    base, n_q = 2 * lm, W + 4 * lm + 2
    qt = [a - b for a, b in zip(D.ar1(rng, n_q, cfg["q_phi"]), D.ar1(rng, n_q, cfg["q_phi"]))]
    qt = [cfg["q_sd"] * v for v in qt]
    kind, mag = fault if fault else (None, 0.0)
    sig_e = math.sqrt(2 * cfg["sigma_v"] ** 2 + 2 * cfg["sigma_qm"] ** 2 * dt ** 2)
    leak = mag * sig_e if kind == "leak" else 0.0
    skew = int(mag) if kind == "clock_skew" else 0
    v = [0.0]
    for t in range(W):
        v.append(v[-1] + qt[t + base] * dt - leak)
    vo = [x + cfg["sigma_v"] * rng.gauss(0, 1) for x in v]
    if kind == "spike":
        vo[rng.randrange(2, W - 2)] += mag * sig_e
    m_full = [qt[j + lm - skew] + cfg["sigma_qm"] * math.sqrt(2) * rng.gauss(0, 1) for j in range(W + 2 * lm)]
    return [vo[t + 1] - vo[t] for t in range(W)], m_full


def features(dv, m_full, cfg):
    W, lm, dt = cfg["W"], cfg["lmax"], cfg["dt"]
    corr = {L: pearson(dv, [m_full[t - L + lm] * dt for t in range(W)]) for L in range(-lm, lm + 1)}
    best = max(corr, key=lambda L: (round(corr[L], 12), -abs(L)))
    e = [dv[t] - m_full[t + lm] * dt for t in range(W)]
    mean = sum(e) / W
    sd = math.sqrt(sum((x - mean) ** 2 for x in e) / (W - 1))
    r1 = S.lag1(e)
    vf = max(1.0 + 2.0 * (1.0 - 1.0 / W) * r1, 1.0 / W) if r1 is not None else 1.0
    med = R.med(e)
    mad = max(1.4826 * R.med([abs(x - med) for x in e]), 1e-12)
    rz = [abs(x - med) / mad for x in e]
    return {"r0": corr[0], "r_best": corr[best], "best_lag": best, "lag_gain": corr[best] - corr[0],
            "abs_z_mean": abs(mean) / (sd * math.sqrt(vf / W)) if sd > 0 else 0.0, "spike_z": max(rz),
            "n_exceed4": sum(1 for v in rz if v > 4)}


def classify(f, thr):
    flags = []
    if f["lag_gain"] > thr["lag_gain"]:
        flags.append("clock_skew")
    if f["spike_z"] > thr["spike_z"] and f["n_exceed4"] <= 3:
        flags.append("spike")
    if f["abs_z_mean"] > thr["abs_z_mean"]:
        flags.append("leak")
    return "clean" if not flags else (flags[0] if len(flags) == 1 else "unresolved")


def confusion_study(cfg):
    rng = random.Random(cfg["seed"])
    null = [features(*sim_window(rng, cfg, None), cfg) for _ in range(cfg["null_trials"])]
    q = 1 - cfg["alpha"] / 3
    thr = {k: R.quantile([f[k] for f in null], q) for k in ("lag_gain", "abs_z_mean", "spike_z")}
    conds = [("clean", None, "none")] + [("clock_skew", ("clock_skew", L), "lag=%d" % L) for L in cfg["skew_lags"]] + \
            [("spike", ("spike", m), "size=%g" % m) for m in cfg["spike_sizes"]] + [("leak", ("leak", m), "rate=%g" % m) for m in cfg["leak_sizes"]]
    rows = []
    for true, fault, name in conds:
        fs = [features(*sim_window(rng, cfg, fault), cfg) for _ in range(cfg["trials"])]
        pred = [classify(f, thr) for f in fs]
        row = {"label": "SYNTHETIC_SIM", "true_class": true, "condition": name, "n": len(fs),
               "mean_r_at_zero_lag": sum(f["r0"] for f in fs) / len(fs), "mean_r_best_lag": sum(f["r_best"] for f in fs) / len(fs)}
        for c in CLASSES + ("unresolved",):
            row["rate_predicted_" + c] = pred.count(c) / len(fs)
        if true == "clock_skew":
            row["share_best_lag_equals_minus_skew"] = sum(1 for f in fs if f["best_lag"] == -int(fault[1])) / len(fs)
        rows.append(row)
    return rows, thr


def p_two_sided(z):
    return max(math.erfc(abs(z) / math.sqrt(2.0)), 1e-300)


def chi2_sf_even(x, m):
    h, term, s = x / 2.0, 1.0, 1.0
    for k in range(1, m):
        term *= h / k
        s += term
    return math.exp(-h) * s


def fleet_stat(name, zs, w=None):
    if name == "mean_signed":
        return abs(sum(zs)) / math.sqrt(len(zs))
    if name == "weighted_signed":
        return abs(sum(a * b for a, b in zip(w, zs))) / math.sqrt(sum(a * a for a in w))
    if name == "max_abs":
        return max(abs(z) for z in zs)
    if name == "fisher_two_sided":
        return -2.0 * sum(math.log(p_two_sided(z)) for z in zs)
    raise ValueError("unknown aggregator")


AGGS = ("mean_signed", "weighted_signed", "max_abs", "fisher_two_sided")


def fleet_study(cfg):
    rows, mask = [], []
    for M in cfg["fleet_sizes"]:
        rng = random.Random("%s|fleet|%s" % (cfg["seed"], M))
        w = [cfg["weak_weight"]] + [1.0] * (M - 1)
        for agg in AGGS:
            null = [fleet_stat(agg, [rng.gauss(0, 1) for _ in range(M)], w) for _ in range(cfg["fleet_trials"])]
            thr = R.quantile(null, 1 - cfg["alpha"])
            power = {}
            for f in cfg["cancel_fractions"]:
                for d in cfg["fleet_deltas"]:
                    hit = 0
                    for _ in range(cfg["fleet_trials"]):
                        zs = [d + rng.gauss(0, 1)] + [-f * d / (M - 1) + rng.gauss(0, 1) for _ in range(M - 1)]
                        hit += fleet_stat(agg, zs, w) > thr
                    power[(f, d)] = hit / cfg["fleet_trials"]
                    rows.append({"label": "SYNTHETIC_SIM", "aggregator": agg, "units": M, "cancel_fraction": f, "breach_delta_sigma": d,
                                 "power": power[(f, d)], "null_threshold": thr})
            md = cfg["masking_delta"]
            p0 = sum(1 for _ in range(cfg["fleet_trials"]) if fleet_stat(agg, [md + rng.gauss(0, 1)] + [rng.gauss(0, 1) for _ in range(M - 1)], w) > thr) / cfg["fleet_trials"]
            p1 = sum(1 for _ in range(cfg["fleet_trials"]) if fleet_stat(agg, [md + rng.gauss(0, 1)] + [-md / (M - 1) + rng.gauss(0, 1) for _ in range(M - 1)], w) > thr) / cfg["fleet_trials"]
            mask.append({"label": "SYNTHETIC_SIM", "aggregator": agg, "units": M, "breach_delta_sigma": md, "power_no_cancellation": p0,
                         "power_full_cancellation": p1, "ratio_full_over_none": p1 / p0 if p0 > 0 else None,
                         "breach_detected_without_cancellation": p0 >= 0.5,
                         "non_compensating_in_this_test": p0 >= 0.5 and p1 >= 0.9 * p0,
                         "flip50_sigma_no_cancellation": D.flip(cfg["fleet_deltas"], [power[(0.0, d)] for d in cfg["fleet_deltas"]], 0.5),
                         "flip90_sigma_no_cancellation": D.flip(cfg["fleet_deltas"], [power[(0.0, d)] for d in cfg["fleet_deltas"]], 0.9)})
    return rows, mask


def disagreement(rng, phi, n, onset, kind, mag):
    x = D.ar1(rng, n, phi)
    for t in range(onset, n):
        x[t] += mag * (t - onset + 1) / 100.0 if kind == "ramp" else mag
    return x


def stat_series(name, par, d, phi, cfg):
    n, out = len(d), [0.0] * len(d)
    if name in ("window_mean_iid", "window_mean_ess"):
        W = par
        ps = [0.0]
        for x in d:
            ps.append(ps[-1] + x)
        vf = 1.0 if name == "window_mean_iid" else D.var_factor_finite(D.rho_fn("ar1", phi), W)
        scale = 1.0 / math.sqrt(vf / W)
        for t in range(W - 1, n):
            out[t] = abs(ps[t + 1] - ps[t + 1 - W]) / W * scale
    elif name == "ewma":
        s, scale = 0.0, math.sqrt((2.0 - par) / par)
        for t, x in enumerate(d):
            s = par * x + (1.0 - par) * s
            out[t] = abs(s) * scale
    elif name == "cusum":
        sp = sn = 0.0
        for t, x in enumerate(d):
            sp, sn = max(0.0, sp + x - par), max(0.0, sn - x - par)
            out[t] = max(sp, sn)
    else:
        raise ValueError("unknown statistic")
    return out


def hold_states(stat, thr, thr_lo, release_n):
    state, below, out = False, 0, []
    for v in stat:
        if not state:
            if v > thr:
                state, below = True, 0
        else:
            below = below + 1 if v <= thr_lo else 0
            if below >= release_n:
                state, below = False, 0
        out.append(state)
    return out


def twin_configs(cfg):
    return ([("window_mean_iid", W) for W in cfg["twin_windows"]] + [("window_mean_ess", W) for W in cfg["twin_windows"]] +
            [("ewma", l) for l in cfg["twin_lambdas"]] + [("cusum", cfg["cusum_k"])])


def twin_study(cfg):
    rows = []
    n, on = cfg["twin_len"], cfg["twin_onset"]
    for phi in cfg["twin_phis"]:
        rng0 = random.Random("%s|twin_null|%s" % (cfg["seed"], phi))
        null = D.ar1(rng0, cfg["twin_null_len"], phi)
        for name, par in twin_configs(cfg):
            ns = stat_series(name, par, null, phi, cfg)
            thr = R.quantile(ns, 1 - 1.0 / cfg["twin_arl0"])
            lo = cfg["release_ratio"] * thr
            null_hold = sum(hold_states(ns, thr, lo, cfg["release_n"])) / len(ns)
            z_a = D.NORM.inv_cdf(1 - 0.5 / cfg["twin_arl0"])
            analytic = sum(1 for v in ns if v > z_a) / len(ns) if name.startswith("window_mean") else None
            for kind, mags in (("ramp", cfg["twin_ramps"]), ("step", cfg["twin_steps"])):
                for mag in mags:
                    rng = random.Random("%s|twin|%s|%s|%s|%s|%s" % (cfg["seed"], phi, name, par, kind, mag))
                    det, delays, frac = 0, [], 0.0
                    for _ in range(cfg["twin_trials"]):
                        d = disagreement(rng, phi, n, on, kind, mag)
                        st = hold_states(stat_series(name, par, d, phi, cfg), thr, lo, cfg["release_n"])
                        first = next((t for t in range(on, n) if st[t]), None)
                        frac += sum(st[on:]) / (n - on)
                        if first is not None:
                            det += 1
                            delays.append(first - on)
                    rows.append({"label": "SYNTHETIC_SIM", "phi": phi, "statistic": name, "parameter": par, "drift": kind,
                                 "magnitude_sigma" + ("_per_100_samples" if kind == "ramp" else ""): mag, "threshold": thr,
                                 "null_hold_fraction": null_hold, "target_exceedance_rate": 1.0 / cfg["twin_arl0"],
                                 "null_exceedance_at_analytic_normal_threshold": analytic,
                                 "detected_fraction": det / cfg["twin_trials"], "median_delay_samples": R.med(delays) if delays else None,
                                 "hold_fraction_after_onset": frac / cfg["twin_trials"], "actuates": False})
    return rows


def twin_fleet_study(cfg):
    phi, W, rows = 0.7, 60, []
    rng0 = random.Random("%s|twinfleet_null" % cfg["seed"])
    ns = stat_series("window_mean_ess", W, D.ar1(rng0, cfg["twin_null_len"], phi), phi, cfg)
    for M in cfg["fleet_twin_sizes"]:
        for corr, q in (("none", 1 - 1.0 / cfg["twin_arl0"]), ("bonferroni", 1 - 1.0 / (cfg["twin_arl0"] * M))):
            if corr == "bonferroni" and M == 1:
                continue
            thr = R.quantile(ns, q)
            lo = cfg["release_ratio"] * thr
            rng = random.Random("%s|twinfleet|%s|%s" % (cfg["seed"], M, corr))
            n, on = cfg["fleet_twin_len"], cfg["twin_onset"]
            null_any = 0.0
            for _ in range(cfg["fleet_twin_trials"]):
                units = [hold_states(stat_series("window_mean_ess", W, D.ar1(rng, n, phi), phi, cfg), thr, lo, cfg["release_n"]) for _ in range(M)]
                null_any += sum(1 for t in range(n) if any(u[t] for u in units)) / n
            delays = []
            for _ in range(cfg["fleet_twin_trials"]):
                units = [hold_states(stat_series("window_mean_ess", W, disagreement(rng, phi, n, on, "ramp" if i == 0 else "step", 2.0 if i == 0 else 0.0), phi, cfg),
                                     thr, lo, cfg["release_n"]) for i in range(M)]
                first = next((t for t in range(on, n) if units[0][t]), None)
                if first is not None:
                    delays.append(first - on)
            rows.append({"label": "SYNTHETIC_SIM", "units": M, "threshold_correction": corr, "fleet_null_hold_fraction": null_any / cfg["fleet_twin_trials"],
                         "per_unit_target_exceedance": 1.0 / cfg["twin_arl0"], "drifting_unit_detected_fraction": len(delays) / cfg["fleet_twin_trials"],
                         "median_delay_samples": R.med(delays) if delays else None, "fleet_rule": "hold if any unit holds", "actuates": False})
    return rows


def run_all3(outdir, cfg=CFG5):
    os.makedirs(outdir, exist_ok=True)
    conf, thr = confusion_study(cfg)
    fl, mask = fleet_study(cfg)
    for name, data in (("fault_confusion", conf), ("fleet_power", fl), ("fleet_masking", mask), ("twin_hold", twin_study(cfg)),
                       ("twin_fleet_hold", twin_fleet_study(cfg))):
        S.write_csv(os.path.join(outdir, name + ".csv"), data)
    manifest = {"config_sha256": hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest(), "config": cfg,
                "script_sha256": R.sha(__file__), "label": "SYNTHETIC_SIM", "fault_thresholds_from_null": thr,
                "tier": "A (assumed); labels only, no actuation, no field claim",
                "not_done": ["flows are autocorrelated Gaussian; real reservoir hydraulics are not modelled",
                             "fleet units are independent; correlated units are untested",
                             "twin disagreement uses known sigma and known phi in the effective-sample-size statistic"]}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


SMALL = dict(CFG5, null_trials=120, trials=40)


class Tests(unittest.TestCase):
    def test_clean_window_has_high_zero_lag_correlation_and_zero_best_lag(self):
        rng = random.Random(1)
        fs = [features(*sim_window(rng, CFG5, None), CFG5) for _ in range(40)]
        self.assertGreater(sum(f["r0"] for f in fs) / 40, 0.9)
        self.assertGreater(sum(1 for f in fs if f["best_lag"] == 0) / 40, 0.6)

    def test_clock_skew_recovers_lag_with_negative_sign_convention(self):
        rng = random.Random(2)
        fs = [features(*sim_window(rng, CFG5, ("clock_skew", 5)), CFG5) for _ in range(30)]
        self.assertGreater(sum(1 for f in fs if f["best_lag"] == -5) / 30, 0.8)
        self.assertGreater(sum(f["lag_gain"] for f in fs) / 30, 0.1)

    def test_confusion_rows_are_proper_rates_and_leak_is_found(self):
        rows, thr = confusion_study(dict(SMALL, skew_lags=[5], spike_sizes=[10], leak_sizes=[0.5]))
        for r in rows:
            self.assertAlmostEqual(sum(r["rate_predicted_" + c] for c in CLASSES + ("unresolved",)), 1.0)
        by = {r["condition"]: r for r in rows}
        self.assertGreater(by["none"]["rate_predicted_clean"], 0.85)
        self.assertGreater(by["rate=0.5"]["rate_predicted_leak"] + by["rate=0.5"]["rate_predicted_unresolved"], 0.8)
        self.assertGreater(by["lag=5"]["rate_predicted_clock_skew"], 0.5)

    def test_chi2_and_fisher_null(self):
        self.assertAlmostEqual(chi2_sf_even(3.0, 1), math.exp(-1.5))
        rng = random.Random(3)
        rej = sum(1 for _ in range(3000) if chi2_sf_even(fleet_stat("fisher_two_sided", [rng.gauss(0, 1) for _ in range(6)]), 6) < 0.05) / 3000
        self.assertLess(abs(rej - 0.05), 0.02)

    def test_signed_mean_is_masked_but_max_abs_is_not(self):
        rows, mask = fleet_study(dict(CFG5, fleet_sizes=[16], fleet_trials=400, fleet_deltas=[4.0], cancel_fractions=[0.0]))
        by = {m["aggregator"]: m for m in mask}
        self.assertFalse(by["mean_signed"]["non_compensating_in_this_test"])
        self.assertTrue(by["max_abs"]["non_compensating_in_this_test"])
        self.assertFalse(by["weighted_signed"]["non_compensating_in_this_test"])
        self.assertFalse(by["weighted_signed"]["breach_detected_without_cancellation"])

    def test_hold_state_machine_hysteresis_and_labels_only(self):
        st = hold_states([0, 2, 2, 0.9, 0.9, 0.9, 0.9], 1.0, 0.8, 3)
        self.assertEqual(st, [False, True, True, True, True, True, True])
        st = hold_states([0, 2, 0.5, 0.5, 0.5, 2], 1.0, 0.8, 3)
        self.assertEqual(st, [False, True, True, True, False, True])

    def test_iid_window_exceeds_analytic_threshold_far_more_often_when_autocorrelated(self):
        cfg = dict(CFG5, twin_windows=[60], twin_lambdas=[0.1], twin_phis=[0.7], twin_ramps=[2], twin_steps=[4], twin_trials=6, twin_null_len=20000)
        rows = twin_study(cfg)
        self.assertTrue(all(r["actuates"] is False for r in rows))
        pick = lambda n: [r for r in rows if r["statistic"] == n and r["drift"] == "step"][0]
        iid, ess = pick("window_mean_iid"), pick("window_mean_ess")
        self.assertGreater(iid["null_exceedance_at_analytic_normal_threshold"], 5 * ess["null_exceedance_at_analytic_normal_threshold"])
        self.assertEqual(ess["detected_fraction"], 1.0)
        self.assertLess(ess["median_delay_samples"], 60)

    def test_end_to_end_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        cfg = dict(CFG5, null_trials=60, trials=10, skew_lags=[5], spike_sizes=[10], leak_sizes=[0.5], fleet_sizes=[4], fleet_trials=100,
                   fleet_deltas=[2, 4], cancel_fractions=[0.0, 1.0], twin_windows=[20], twin_lambdas=[0.1], twin_phis=[0.0], twin_ramps=[2],
                   twin_steps=[4], twin_trials=3, twin_null_len=3000, fleet_twin_sizes=[1, 4], fleet_twin_len=800, fleet_twin_trials=3)
        man = run_all3(d, cfg)
        for n in ("fault_confusion", "fleet_power", "fleet_masking", "twin_hold", "twin_fleet_hold"):
            self.assertTrue(os.path.exists(os.path.join(d, n + ".csv")))
        self.assertEqual(man["label"], "SYNTHETIC_SIM")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run_all3(sys.argv[1])
    else:
        unittest.main()
