# SPDX-License-Identifier: MIT OR Apache-2.0
"""Periphyton resuspension risk: stabilization-path ablation and score calibration harness.

Part A reproduces the supplied scoring rule with switches for its two EPS stabilization paths and a
coherent single-path alternative (design proposal). Part B is a calibration harness: leave-one-site-out
and within-site blocked validation of a mixed-effects style model against the supplied score.
Everything simulated is SYNTHETIC_SIM; real field events are not used. Tier A (assumed).
Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, unittest

COMMUNITY_VCR = {"Bacillariophyta": 0.60, "Cyanobacteria": 0.12, "Mixed": 0.22}
P0 = dict(k_det=0.05, beta=1.2, gamma_eps=0.75, tau_cr_clean=0.06, biostab=4.0, w_tau=0.1, w_tss=0.001, w_ntu=0.005, norm=0.2)
THRESH = (0.15, 0.4, 0.7)
CONFIGS = ("both_paths", "rate_path_only", "shear_path_only", "neither_path", "coherent_single_path")


def detachment(v, eps, vcr, p, rate_path=True):
    if v <= vcr:
        return 0.0
    base = p["k_det"] * (v - vcr) ** p["beta"]
    return base / (1.0 + p["gamma_eps"] * eps) if rate_path else base


def score(s, p=P0, community="Mixed", config="both_paths"):
    vcr = COMMUNITY_VCR[community]
    if config == "coherent_single_path":
        f = 1.0 + p["gamma_eps"] * s["eps"]
        det = detachment(s["v"], 0.0, vcr * math.sqrt(f), p, rate_path=False)
        tau_cr = p["tau_cr_clean"] * f
    else:
        det = detachment(s["v"], s["eps"], vcr, p, rate_path=config in ("both_paths", "rate_path_only"))
        tau_cr = p["tau_cr_clean"] * (p["biostab"] if config in ("both_paths", "shear_path_only") else 1.0)
    tau_term = p["w_tau"] * max(0.0, s["tau"] - tau_cr)
    tss_term = p["w_tss"] * s["tss"] if s.get("tss") is not None else 0.0
    ntu_term = p["w_ntu"] * s["ntu"] if s.get("ntu") is not None else 0.0
    raw = det + tau_term + tss_term + ntu_term
    return {"det": det, "tau_cr": tau_cr, "raw": raw, "risk": min(1.0, raw / p["norm"]), "tau_term": tau_term,
            "tss_term": tss_term, "ntu_term": ntu_term}


def action(risk, det, pfas_ng_g, unknown_det_threshold=0.05, known_det_threshold=0.01):
    pfas_risk = (pfas_ng_g is not None and pfas_ng_g > 0 and det > known_det_threshold) or (pfas_ng_g is None and det > unknown_det_threshold)
    if risk > THRESH[2] or pfas_risk:
        return "resuspension_blocked"
    return "review_required" if risk > THRESH[1] else ("sample" if risk > THRESH[0] else "monitor")


def ablation(p=P0, community="Mixed"):
    grid = [dict(v=v, tau=t, eps=e, tss=s, ntu=n) for v in (0.15, 0.25, 0.35, 0.5, 0.65, 0.8, 1.0, 1.3)
            for t in (0.05, 0.1, 0.2, 0.3, 0.45, 0.6) for e in (0.0, 1.0, 2.0, 4.0, 8.0) for s in (0.0, 10.0, 50.0) for n in (0.0, 5.0, 20.0)]
    full = [action(score(g, p, community, "both_paths")["risk"], score(g, p, community, "both_paths")["det"], 5.2) for g in grid]
    rows = []
    for cfg in CONFIGS:
        sc = [score(g, p, community, cfg) for g in grid]
        acts = [action(x["risk"], x["det"], 5.2) for x in sc]
        rows.append({"label": "SYNTHETIC_SIM", "config": cfg, "cells": len(grid), "mean_risk": sum(x["risk"] for x in sc) / len(sc),
                     "share_of_raw_from_detachment_and_shear": sum(x["det"] + x["tau_term"] for x in sc) / max(1e-12, sum(x["raw"] for x in sc)),
                     "fraction_action_differs_from_both_paths": sum(1 for a, b in zip(acts, full) if a != b) / len(grid),
                     **{"fraction_" + k: sum(1 for a in acts if a == k) / len(acts) for k in ("monitor", "sample", "review_required", "resuspension_blocked")}})
    eps0 = [g for g in grid if g["eps"] == 0.0]
    hidden = sum(1 for g in eps0 if p["tau_cr_clean"] < g["tau"] <= p["tau_cr_clean"] * p["biostab"])
    consistency = [{"eps_mg_per_g": e, "rate_divisor_factor": 1.0 + p["gamma_eps"] * e, "shear_path_factor_supplied": p["biostab"],
                    "coherent_tau_cr_factor": 1.0 + p["gamma_eps"] * e, "coherent_vcr_factor": math.sqrt(1.0 + p["gamma_eps"] * e)} for e in (0.0, 2.0, 4.0, 8.0)]
    return rows, {"bare_bed_cells_where_shear_path_hides_excess": hidden, "bare_bed_cells": len(eps0)}, consistency


def solve(a, b):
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


def make_events(rng, n_sites=8, per_site=32, truth=(0.2, 0.5, 0.4, 0.3), sd_site=0.4, sd_season=0.2, sd_noise=0.3, null=False):
    u = [rng.gauss(0, sd_site) for _ in range(n_sites)]
    vs = [rng.gauss(0, sd_season) for _ in range(4)]
    ev = []
    for i in range(n_sites):
        for j in range(per_site):
            v = rng.uniform(0.2, 1.0)
            tau = 1.5 * v * v * math.exp(rng.gauss(0, 0.25))
            q = 4.0 * v * math.exp(rng.gauss(0, 0.2))
            tss = 15.0 * math.exp(rng.gauss(0, 0.6)) * (1 + v)
            ev.append({"site": i, "season": j % 4, "order": j, "v": v, "tau": tau, "q": q, "tss": tss, "ntu": 0.3 * tss * math.exp(rng.gauss(0, 0.2)),
                       "eps": rng.uniform(0.5, 8.0), "pfas": None if rng.random() < 0.3 else math.exp(rng.gauss(1.5, 0.7))})
    for e in ev:
        z = [(e["tau"] - 0.8) / 0.5, (e["q"] - 3.0) / 1.5, (math.log(e["tss"]) - 3.3) / 0.7, 0.0 if e["pfas"] is None else (math.log(e["pfas"]) - 1.5) / 0.7]
        e["pfas_missing"] = 1.0 if e["pfas"] is None else 0.0
        e["z"] = z
        e["y"] = rng.gauss(0, sd_noise) if null else sum(b * x for b, x in zip(truth, z)) + u[e["site"]] + vs[e["season"]] + rng.gauss(0, sd_noise)
    return ev


def design(e):
    return [1.0] + e["z"] + [e["pfas_missing"]] + [1.0 if e["season"] == k else 0.0 for k in (1, 2, 3)]


def ols(X, y, lam=1e-6):
    p = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) + (lam if i == j else 0.0) for j in range(p)] for i in range(p)]
    return solve(A, [sum(r[i] * yy for r, yy in zip(X, y)) for i in range(p)])


def rank(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = rank(a), rank(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den > 0 else 0.0


def fit_models(train):
    X, y = [design(e) for e in train], [e["y"] for e in train]
    beta = ols(X, y)
    res = [yy - sum(b * x for b, x in zip(beta, r)) for r, yy in zip(X, y)]
    by = {}
    for e, r in zip(train, res):
        by.setdefault(e["site"], []).append(r)
    within = [x - sum(v) / len(v) for v in by.values() for x in v]
    s2 = sum(w * w for w in within) / max(1, len(within) - len(by))
    means = [sum(v) / len(v) for v in by.values()]
    mbar = sum(means) / len(means)
    su2 = max(0.0, sum((m - mbar) ** 2 for m in means) / max(1, len(means) - 1) - s2 / (len(train) / len(by)))
    u = {s: (len(v) * su2 / (len(v) * su2 + s2)) * (sum(v) / len(v)) if su2 > 0 else 0.0 for s, v in by.items()}
    sc = [score(e)["risk"] for e in train]
    ms, my = sum(sc) / len(sc), sum(y) / len(y)
    sxx = sum((s - ms) ** 2 for s in sc)
    slope = sum((s - ms) * (yy - my) for s, yy in zip(sc, y)) / sxx if sxx > 0 else 0.0
    return {"beta": beta, "u": u, "s2": s2, "su2": su2, "hand": (my - slope * ms, slope), "ybar": my}


def predict(m, e, which, use_site=False):
    if which == "hand_score_rescaled":
        return m["hand"][0] + m["hand"][1] * score(e)["risk"]
    base = sum(b * x for b, x in zip(m["beta"], design(e)))
    return base + (m["u"].get(e["site"], 0.0) if (which == "mixed_with_site_effect" and use_site) else 0.0)


def cv(events):
    out = []
    sites = sorted({e["site"] for e in events})
    schemes = {"leave_one_site_out": [([e for e in events if e["site"] != s], [e for e in events if e["site"] == s]) for s in sites],
               "within_site_last_quarter": [([e for e in events if e["site"] == s and e["order"] < 24] + [e for e in events if e["site"] != s],
                                             [e for e in events if e["site"] == s and e["order"] >= 24]) for s in sites]}
    for name, folds in schemes.items():
        for which in ("hand_score_rescaled", "fixed_effects_regression", "mixed_with_site_effect"):
            sse = sst = 0.0
            pred, obs = [], []
            for tr, te in folds:
                m = fit_models(tr)
                for e in te:
                    p = predict(m, e, which, use_site=(name == "within_site_last_quarter"))
                    sse += (e["y"] - p) ** 2
                    sst += (e["y"] - m["ybar"]) ** 2
                    pred.append(p); obs.append(e["y"])
            out.append({"label": "SYNTHETIC_SIM", "scheme": name, "model": which, "n_test": len(obs), "out_of_sample_r2": 1.0 - sse / sst,
                        "spearman": spearman(pred, obs)})
    return out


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


def run(outdir, seed=42):
    os.makedirs(outdir, exist_ok=True)
    rows, hidden, cons = ablation()
    write_csv(os.path.join(outdir, "stabilization_ablation.csv"), rows)
    write_csv(os.path.join(outdir, "stabilization_consistency.csv"), cons)
    rng = random.Random(seed)
    write_csv(os.path.join(outdir, "calibration_cv_signal.csv"), cv(make_events(rng)))
    write_csv(os.path.join(outdir, "calibration_cv_null.csv"), cv(make_events(rng, null=True)))
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    manifest = {"label": "SYNTHETIC_SIM", "params": P0, "bare_bed_check": hidden, "script_sha256": h.hexdigest(),
                "tier": "A (assumed); no field events used"}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


class Tests(unittest.TestCase):
    def test_reference_scenario_matches_hand_calculation(self):
        s = dict(v=0.35, tau=0.25, eps=4.5, tss=45.0, ntu=12.0)
        r = score(s)
        det = 0.05 * (0.35 - 0.22) ** 1.2 / (1 + 0.75 * 4.5)
        self.assertAlmostEqual(r["det"], det, places=12)
        self.assertAlmostEqual(r["tau_cr"], 0.24)
        self.assertAlmostEqual(r["raw"], det + 0.1 * 0.01 + 0.045 + 0.06, places=12)
        self.assertAlmostEqual(r["risk"], min(1.0, r["raw"] / 0.2))
        self.assertEqual(action(r["risk"], r["det"], 5.2), "review_required")

    def test_shear_path_ignores_eps_and_hides_bare_bed_excess(self):
        a = score(dict(v=0.3, tau=0.15, eps=0.0, tss=0.0, ntu=0.0), config="both_paths")
        b = score(dict(v=0.3, tau=0.15, eps=0.0, tss=0.0, ntu=0.0), config="rate_path_only")
        self.assertEqual(a["tau_term"], 0.0)
        self.assertGreater(b["tau_term"], 0.0)
        self.assertEqual(score(dict(v=0.3, tau=0.5, eps=0.0, tss=0, ntu=0))["tau_cr"], score(dict(v=0.3, tau=0.5, eps=8.0, tss=0, ntu=0))["tau_cr"])

    def test_coherent_factor_is_four_at_gamma_0p75_and_eps_4(self):
        self.assertAlmostEqual(1 + P0["gamma_eps"] * 4.0, 4.0)
        r = score(dict(v=0.5, tau=0.5, eps=4.0, tss=0, ntu=0), config="coherent_single_path")
        self.assertAlmostEqual(r["tau_cr"], 0.24)

    def test_ablation_rows_and_turbidity_dominance(self):
        rows, hidden, cons = ablation()
        by = {r["config"]: r for r in rows}
        self.assertEqual(set(by), set(CONFIGS))
        self.assertEqual(by["both_paths"]["fraction_action_differs_from_both_paths"], 0.0)
        self.assertGreater(by["neither_path"]["mean_risk"], by["both_paths"]["mean_risk"])
        self.assertGreater(hidden["bare_bed_cells_where_shear_path_hides_excess"], 0)
        self.assertLess(by["both_paths"]["share_of_raw_from_detachment_and_shear"], 0.5)

    def test_harness_rewards_signal_and_does_not_invent_skill_on_noise(self):
        rng = random.Random(7)
        sig = {(r["scheme"], r["model"]): r for r in cv(make_events(rng))}
        self.assertGreater(sig[("leave_one_site_out", "fixed_effects_regression")]["out_of_sample_r2"], 0.3)
        nul = {(r["scheme"], r["model"]): r for r in cv(make_events(rng, null=True))}
        for r in nul.values():
            self.assertLess(r["out_of_sample_r2"], 0.1)

    def test_end_to_end_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        man = run(d)
        for n in ("stabilization_ablation", "stabilization_consistency", "calibration_cv_signal", "calibration_cv_null"):
            self.assertTrue(os.path.exists(os.path.join(d, n + ".csv")))
        self.assertEqual(man["label"], "SYNTHETIC_SIM")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        unittest.main()
