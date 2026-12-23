# SPDX-License-Identifier: MIT OR Apache-2.0
"""Minimum detectable magnitude and closure detection limit, by Monte Carlo.

Everything simulated is labelled SYNTHETIC_SIM. Optional real-data anchoring estimates
noise autocorrelation and gap lengths from train clean rows without choosing any threshold.
Builds on aquasense_closure_replay.py and aquasense_replay_sensitivity.py (same folder).
Standard library only. Tier A (assumed): no field detection limit is claimed.
"""
import csv, json, math, os, sys, random, hashlib, statistics, unittest
import aquasense_closure_replay as R
import aquasense_replay_sensitivity as S

CFG4 = dict(S.CFG2, phis=[0.0, 0.5, 0.9], gaps=[0, 30, 120], sigmas=[0.05, 0.5], deltas=[0.5, 1, 1.5, 2, 3, 4, 6, 8],
            trials=40, hist=120, length=200, k=0.5, h=8.0, norm_len=3000, alpha=0.01,
            h_grid=[4, 6, 8, 12, 16, 24, 32, 48, 64], fa_target=0.05, cal_trials=60,
            mc_windows=[10, 60, 240], mc_trials=4000,
            mc_scenarios=[["ar1", 0.0], ["ar1", 0.3], ["ar1", 0.6], ["ar1", 0.9], ["differenced_white", 0.0]])
NORM = statistics.NormalDist()


def ar1(rng, n, phi):
    if not 0.0 <= phi < 1.0:
        raise ValueError("phi must be in [0, 1)")
    s, x = math.sqrt(1.0 - phi * phi), rng.gauss(0, 1)
    out = [x]
    for _ in range(n - 1):
        x = phi * x + s * rng.gauss(0, 1)
        out.append(x)
    return out


def rho_fn(kind, par):
    if kind == "ar1":
        return lambda k: par ** k
    if kind == "differenced_white":
        return lambda k: -0.5 if k == 1 else 0.0
    raise ValueError("unknown scenario")


def var_factor_finite(rho, W):
    return 1.0 + 2.0 * sum((1.0 - k / W) * rho(k) for k in range(1, W))


def var_factor_infinite(rho, kmax=2000):
    return 1.0 + 2.0 * sum(rho(k) for k in range(1, kmax))


def window_mean_study(scn, W, alpha, trials, rng):
    kind, par = scn
    rho = rho_fn(kind, par)
    means = []
    for _ in range(trials):
        if kind == "ar1":
            v = ar1(rng, W, par)
        else:
            nu = [rng.gauss(0, 1) / math.sqrt(2.0) for _ in range(W + 1)]
            v = [nu[i + 1] - nu[i] for i in range(W)]
        means.append(sum(v) / W)
    z, z90 = NORM.inv_cdf(1 - alpha), NORM.inv_cdf(0.9)
    vf_fin, vf_inf = var_factor_finite(rho, W), var_factor_infinite(rho)
    sd_fin, sd_inf = math.sqrt(max(vf_fin, 0.0) / W), math.sqrt(max(vf_inf, 0.0) / W)
    thr = R.quantile(means, 1 - alpha)
    dl_fin, dl_inf = z * sd_fin, z * sd_inf
    return {"label": "SYNTHETIC_SIM", "scenario": kind, "parameter": par, "window_W": W, "alpha": alpha, "trials": trials,
            "n_eff_finite": W / vf_fin if vf_fin > 0 else None, "empirical_sd_of_window_mean": statistics.pstdev(means),
            "formula_sd_finite": sd_fin, "formula_sd_infinite_sum": sd_inf,
            "empirical_threshold": thr, "dl_formula_finite": dl_fin, "dl_formula_infinite_sum": dl_inf,
            "false_alarm_rate_at_dl_finite": sum(1 for m in means if m > dl_fin) / trials,
            "false_alarm_rate_at_dl_infinite_sum": sum(1 for m in means if m > dl_inf) / trials,
            "empirical_flip50_sigma": thr - R.med(means), "empirical_flip90_sigma": thr - R.quantile(means, 0.10),
            "predicted_flip50_sigma": dl_fin, "predicted_flip90_sigma": dl_fin + z90 * sd_fin}


def sim_rows(rng, phi, sigma, n, s0, delta, gap):
    x = [sigma * v for v in ar1(rng, n, phi)]
    t, cur = [], 0.0
    for i in range(n):
        if gap > 0 and i == s0 + 10:
            cur += gap
        t.append(cur)
        cur += 1.0
    return [{"t": t[i], "x": x[i] + (delta * sigma if i >= s0 else 0.0)} for i in range(n)]


def calibrate(rng, phi, sigma, cfg):
    rows = sim_rows(rng, phi, sigma, cfg["norm_len"], cfg["norm_len"], 0.0, 0)
    return R.norm_fit([v for v in S.innov(rows, "x", "median", cfg) if v is not None])


def z_events(rows, norm, cfg, h):
    zs = [R.z(v, norm) for v in S.innov(rows, "x", "median", cfg)]
    ev, _ = S.events(zs, R.segments(rows, cfg["gap_s"]), cfg["k"], h, "reset_on_alarm", cfg["leak"])
    return ev


def detected(rows, norm, cfg, s0, h=None):
    return any(s0 <= i < s0 + cfg["length"] for i in z_events(rows, norm, cfg, cfg["h"] if h is None else h))


def calibrate_h(rng, phi, sigma, norm, cfg):
    s0 = cfg["hist"]
    n = s0 + cfg["length"] + 20
    hits = {h: 0 for h in cfg["h_grid"]}
    for _ in range(cfg["cal_trials"]):
        rows = sim_rows(rng, phi, sigma, n, s0, 0.0, 0)
        zs = [R.z(v, norm) for v in S.innov(rows, "x", "median", cfg)]
        seg = R.segments(rows, cfg["gap_s"])
        for h in cfg["h_grid"]:
            ev, _ = S.events(zs, seg, cfg["k"], h, "reset_on_alarm", cfg["leak"])
            hits[h] += any(s0 <= i < s0 + cfg["length"] for i in ev)
    for h in cfg["h_grid"]:
        if hits[h] / cfg["cal_trials"] <= cfg["fa_target"]:
            return h, hits[h] / cfg["cal_trials"], True
    h = cfg["h_grid"][-1]
    return h, hits[h] / cfg["cal_trials"], False


def flip(deltas, tprs, level):
    if tprs[0] >= level:
        return deltas[0]
    for (d0, t0), (d1, t1) in zip(zip(deltas, tprs), zip(deltas[1:], tprs[1:])):
        if t0 < level <= t1:
            return d0 + (level - t0) * (d1 - d0) / (t1 - t0)
    return None


def pipeline_study(cfg):
    curves, flips = [], []
    for phi in cfg["phis"]:
        for sigma in cfg["sigmas"]:
            norm = calibrate(random.Random("%s|norm|%s|%s" % (cfg["seed"], phi, sigma)), phi, sigma, cfg)
            h, cal_fa, ok = calibrate_h(random.Random("%s|cal|%s|%s" % (cfg["seed"], phi, sigma)), phi, sigma, norm, cfg)
            for gap in cfg["gaps"]:
                rng = random.Random("%s|%s|%s|%s" % (cfg["seed"], phi, sigma, gap))
                s0 = cfg["hist"]
                n = s0 + cfg["length"] + 20
                tp = []
                for delta in [0.0] + list(cfg["deltas"]):
                    hit = sum(detected(sim_rows(rng, phi, sigma, n, s0, delta, gap), norm, cfg, s0, h) for _ in range(cfg["trials"]))
                    tp.append(hit / cfg["trials"])
                    curves.append({"label": "SYNTHETIC_SIM", "phi": phi, "noise_sigma": sigma, "gap_rows_after_onset": gap, "h_used": h,
                                   "delta_sigma": delta, "rate": hit / cfg["trials"], "is_null_false_alarm": delta == 0.0})
                f50, f90 = flip(cfg["deltas"], tp[1:], 0.5), flip(cfg["deltas"], tp[1:], 0.9)
                flips.append({"label": "SYNTHETIC_SIM", "phi": phi, "noise_sigma": sigma, "gap_rows_after_onset": gap,
                              "h_used": h, "calibration_null_false_alarm": cal_fa, "null_false_alarm_controlled": ok,
                              "null_false_alarm_rate_in_cell": tp[0], "flip50_sigma": f50, "flip90_sigma": f90,
                              "flip50_absolute": None if f50 is None else f50 * sigma,
                              "flip90_absolute": None if f90 is None else f90 * sigma,
                              "segment_reset_expected": gap > cfg["gap_s"]})
    return curves, flips


def noise_anchors(part, cfg):
    out = []
    for c in R.CH:
        inn = S.innov(part["train"], c, "median", cfg)
        cl = [v if R.label(d) == "clean" else None for v, d in zip(inn, part["train"])]
        out.append({"channel": c, "innovation_mad": S.mad(cl), "innovation_lag1_autocorr": S.lag1(cl),
                    "n_clean_innovations": sum(1 for v in cl if v is not None)})
    ts = [d["t"] for d in part["train"]]
    dts = [b - a for a, b in zip(ts, ts[1:])]
    out.append({"channel": "time_gaps_train", "gaps_gt_1p5s_le_gap_s": sum(1 for x in dts if 1.5 < x <= cfg["gap_s"]),
                "gaps_gt_gap_s": sum(1 for x in dts if x > cfg["gap_s"]), "max_gap_s": max(dts) if dts else None,
                "median_gap_gt_gap_s": R.med([x for x in dts if x > cfg["gap_s"]]) if any(x > cfg["gap_s"] for x in dts) else None})
    return out


def run_study(outdir, fused=None, splits=None, cfg=CFG4):
    os.makedirs(outdir, exist_ok=True)
    rng = random.Random(cfg["seed"])
    mc = [window_mean_study(tuple(s), W, cfg["alpha"], cfg["mc_trials"], rng) for s in cfg["mc_scenarios"] for W in cfg["mc_windows"]]
    curves, flips = pipeline_study(cfg)
    S.write_csv(os.path.join(outdir, "window_mean_formula_check.csv"), mc)
    S.write_csv(os.path.join(outdir, "detector_rate_curves.csv"), curves)
    S.write_csv(os.path.join(outdir, "detector_flip_points.csv"), flips)
    manifest = {"config_sha256": hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest(), "config": cfg,
                "script_sha256": R.sha(__file__), "label": "SYNTHETIC_SIM", "tier": "A (assumed); no field detection limit",
                "not_done": ["h is calibrated per (phi, sigma) at gap 0 to a null false-alarm target and then held fixed across gaps",
                             "flip points use one simulated channel, not the eight-channel combined score",
                             "gap is a single time jump placed 10 rows after onset"]}
    if fused and splits:
        part = S.split_parts(S.load_rows(fused), splits)
        S.write_csv(os.path.join(outdir, "noise_anchors_train_clean.csv"), noise_anchors(part, cfg))
        manifest["inputs_sha256"] = {os.path.basename(p): R.sha(p) for p in (fused, splits)}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


class Tests(unittest.TestCase):
    def test_variance_factors(self):
        self.assertAlmostEqual(var_factor_finite(rho_fn("ar1", 0.0), 50), 1.0)
        self.assertAlmostEqual(var_factor_finite(rho_fn("differenced_white", 0), 40), 1.0 / 40)
        self.assertAlmostEqual(var_factor_infinite(rho_fn("ar1", 0.5)), 3.0, places=6)
        self.assertAlmostEqual(var_factor_infinite(rho_fn("differenced_white", 0)), 0.0)

    def test_monte_carlo_matches_finite_formula_and_not_the_infinite_sum_for_differenced_noise(self):
        rng = random.Random(1)
        a = window_mean_study(("ar1", 0.5), 60, 0.01, 3000, rng)
        self.assertLess(abs(a["empirical_sd_of_window_mean"] / a["formula_sd_finite"] - 1.0), 0.1)
        d = window_mean_study(("differenced_white", 0.0), 60, 0.01, 3000, rng)
        self.assertEqual(d["dl_formula_infinite_sum"], 0.0)
        self.assertGreater(d["false_alarm_rate_at_dl_infinite_sum"], 0.3)
        self.assertLess(d["false_alarm_rate_at_dl_finite"], 0.05)

    def test_flip_interpolation(self):
        self.assertAlmostEqual(flip([1, 2, 4], [0.1, 0.5, 1.0], 0.5), 2.0)
        self.assertAlmostEqual(flip([1, 2, 4], [0.1, 0.4, 1.0], 0.7), 3.0)
        self.assertIsNone(flip([1, 2], [0.1, 0.2], 0.9))

    def test_pipeline_detects_large_shift_and_not_small_one(self):
        cfg = dict(CFG4, phis=[0.0], sigmas=[0.1], gaps=[0], deltas=[0.5, 8], trials=12, norm_len=1500, cal_trials=20)
        curves, flips = pipeline_study(cfg)
        r = {c["delta_sigma"]: c["rate"] for c in curves}
        self.assertGreater(r[8], 0.8)
        self.assertGreaterEqual(r[8], r[0.5])
        self.assertLessEqual(r[0.0], 0.5)
        self.assertTrue(flips[0]["null_false_alarm_controlled"])

    def test_noise_anchors_on_synthetic_rows(self):
        rows = S.synth(900)
        out = noise_anchors({"train": rows}, CFG4)
        self.assertEqual(len(out), len(R.CH) + 1)
        self.assertEqual(out[-1]["gaps_gt_gap_s"], 0)

    def test_end_to_end_writes_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        cfg = dict(CFG4, phis=[0.0], sigmas=[0.1], gaps=[0, 120], deltas=[2, 8], trials=4, norm_len=800, cal_trials=6, mc_windows=[10],
                   mc_trials=300, mc_scenarios=[["ar1", 0.5]])
        man = run_study(d, cfg=cfg)
        for n in ("window_mean_formula_check", "detector_rate_curves", "detector_flip_points"):
            self.assertTrue(os.path.exists(os.path.join(d, n + ".csv")))
        self.assertEqual(man["label"], "SYNTHETIC_SIM")


if __name__ == "__main__":
    if len(sys.argv) in (2, 4):
        run_study(sys.argv[1], *(sys.argv[2:4] if len(sys.argv) == 4 else ()))
    else:
        unittest.main()
