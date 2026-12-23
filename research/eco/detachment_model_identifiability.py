# SPDX-License-Identifier: MIT OR Apache-2.0
"""Profile-likelihood identifiability for a detachment model with EPS stabilization.

Model for velocity v above the critical velocity vcr:  rate = k * (v - vcr)^beta / (1 + gamma * EPS)
Noise: multiplicative (log-normal), sigma unknown and profiled out. Because log(rate) is linear in
(log k, beta) once gamma and vcr are fixed, every profile is computed exactly on a grid of gamma and vcr.
Synthetic designs only unless the caller supplies flume data. Tier A (assumed). Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, unittest

CHI2_1DOF_95 = 3.841458820694124
CFG = dict(seed=42, k_true=0.05, beta_true=1.2, gamma_true=0.75, vcr_true=0.22, sigma_log=0.2, n=30,
           gamma_grid_max=10.0, gamma_step=0.05, vcr_grid=[0.20, 0.21, 0.22, 0.23, 0.24], beta_grid=[0.5 + 0.1 * i for i in range(31)],
           k_grid_log10=[-3.0 + 0.1 * i for i in range(46)], designs={"single_eps": [4.0], "three_eps": [0.5, 4.0, 10.0]})


def simulate(rng, cfg, eps_levels, confounded=False):
    out = []
    for i in range(cfg["n"]):
        v = rng.uniform(cfg["vcr_true"] + 0.05, 0.9)
        e = (eps_levels[min(len(eps_levels) - 1, int((v - 0.27) / 0.65 * len(eps_levels)))] if confounded else eps_levels[i % len(eps_levels)])
        mean = cfg["k_true"] * (v - cfg["vcr_true"]) ** cfg["beta_true"] / (1 + cfg["gamma_true"] * e)
        out.append((v, e, mean * math.exp(rng.gauss(0, cfg["sigma_log"]))))
    return out


def _rss(data, vcr, gamma, a=None, beta=None):
    xs, ys = [], []
    for v, e, r in data:
        if v <= vcr or r <= 0:
            return None
        xs.append(math.log(v - vcr))
        ys.append(math.log(r) + math.log(1.0 + gamma * e))
    n = len(xs)
    if a is None and beta is None:
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        if sxx <= 0:
            return None
        b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
        a0 = my - b * mx
    elif a is not None and beta is None:
        sxx = sum(x * x for x in xs)
        b = sum(x * (y - a) for x, y in zip(xs, ys)) / sxx if sxx > 0 else 0.0
        a0 = a
    elif a is None:
        b = beta
        a0 = sum(y - beta * x for x, y in zip(xs, ys)) / n
    else:
        a0, b = a, beta
    return sum((y - a0 - b * x) ** 2 for x, y in zip(xs, ys)), a0, b


def best(data, cfg, fixed=None):
    fixed = fixed or {}
    gammas = [fixed["gamma"]] if "gamma" in fixed else [i * cfg["gamma_step"] for i in range(int(cfg["gamma_grid_max"] / cfg["gamma_step"]) + 1)]
    vcrs = [fixed["vcr"]] if "vcr" in fixed else cfg["vcr_grid"]
    top = None
    for vcr in vcrs:
        for g in gammas:
            r = _rss(data, vcr, g, fixed.get("a"), fixed.get("beta"))
            if r is not None and (top is None or r[0] < top[0]):
                top = (r[0], r[1], r[2], g, vcr)
    return top


def profile(data, cfg, name, grid, vcr_known=True):
    n = len(data)
    base_fixed = {"vcr": cfg["vcr_true"]} if vcr_known else {}
    free = best(data, cfg, base_fixed)
    free_stat = n * math.log(free[0] / n)
    rows = []
    for g in grid:
        fixed = dict(base_fixed)
        if name == "k":
            fixed["a"] = math.log(g)
        elif name == "beta":
            fixed["beta"] = g
        else:
            fixed["gamma"] = g
        b = best(data, cfg, fixed)
        rows.append({"parameter": name, "value": g, "delta_minus2logL": None if b is None else n * math.log(b[0] / n) - free_stat})
    inside = [r for r in rows if r["delta_minus2logL"] is not None and r["delta_minus2logL"] <= CHI2_1DOF_95]
    lo, hi = (min(r["value"] for r in inside), max(r["value"] for r in inside)) if inside else (None, None)
    bounded = bool(inside) and lo > min(grid) and hi < max(grid)
    return rows, {"parameter": name, "ci95_low": lo, "ci95_high": hi, "grid_low": min(grid), "grid_high": max(grid),
                  "status": "identifiable_within_grid" if bounded else "not_bounded_by_grid", "mle_value": {"k": 10 ** (free[1] / math.log(10)), "beta": free[2], "gamma": free[3]}[name]}


def _same(a, b):
    return (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= 1e-9 * max(1.0, abs(a)))


def study(cfg=CFG, vcr_known=True):
    rng = random.Random(cfg["seed"])
    summary, curves = [], []
    cfg2 = dict(cfg, gamma_grid_max=2 * cfg["gamma_grid_max"])
    grid_of = lambda c: [i * c["gamma_step"] for i in range(int(c["gamma_grid_max"] / c["gamma_step"]) + 1)]
    gamma_grid = grid_of(cfg)
    for dname, levels in cfg["designs"].items():
        for confounded in (False, True) if len(levels) > 1 else (False,):
            data = simulate(rng, cfg, levels, confounded)
            tag = dname + ("_confounded_with_velocity" if confounded else "")
            for name, grid in (("k", [10 ** x for x in cfg["k_grid_log10"]]), ("beta", cfg["beta_grid"]), ("gamma", gamma_grid)):
                rows, s = profile(data, cfg, name, grid, vcr_known)
                _, s2 = profile(data, cfg2, name, grid_of(cfg2) if name == "gamma" else grid, vcr_known)
                stable = _same(s["ci95_low"], s2["ci95_low"]) and _same(s["ci95_high"], s2["ci95_high"])
                if s["status"] == "identifiable_within_grid" and not stable:
                    s["status"] = "bounded_only_by_gamma_limit"
                s["ci95_high_with_doubled_gamma_limit"] = s2["ci95_high"]
                curves += [dict(r, design=tag, label="SYNTHETIC_SIM") for r in rows]
                truth = {"k": cfg["k_true"], "beta": cfg["beta_true"], "gamma": cfg["gamma_true"]}[name]
                summary.append(dict(s, design=tag, label="SYNTHETIC_SIM", truth=truth,
                                    truth_inside_ci=s["ci95_low"] is not None and s["ci95_low"] <= truth <= s["ci95_high"],
                                    vcr_treated_as="known" if vcr_known else "estimated on a grid"))
    return summary, curves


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


def run(outdir, cfg=CFG):
    os.makedirs(outdir, exist_ok=True)
    known, c1 = study(cfg, True)
    unknown, c2 = study(cfg, False)
    write_csv(os.path.join(outdir, "identifiability_summary.csv"), known + unknown)
    write_csv(os.path.join(outdir, "profile_curves.csv"), c1 + c2)
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    manifest = {"label": "SYNTHETIC_SIM", "config": {k: v for k, v in cfg.items()}, "script_sha256": h.hexdigest(),
                "tier": "A (assumed); no flume data used",
                "eps_stabilization_check": {"gamma": cfg["gamma_true"], "eps_mg_per_g": 4.0, "stabilization_factor": 1 + cfg["gamma_true"] * 4.0}}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


SMALL = dict(CFG, gamma_step=0.1, vcr_grid=[0.22], beta_grid=[0.5 + 0.2 * i for i in range(16)], k_grid_log10=[-3.0 + 0.2 * i for i in range(23)])


class Tests(unittest.TestCase):
    def test_stabilization_factor_arithmetic(self):
        self.assertAlmostEqual(1 + CFG["gamma_true"] * 4.0, 4.0)

    def test_log_linear_fit_recovers_parameters_without_noise(self):
        data = [(v, 4.0, 0.05 * (v - 0.22) ** 1.2 / (1 + 0.75 * 4.0)) for v in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)]
        rss, a, b, g, vcr = best(data, dict(SMALL, gamma_step=0.05), {"vcr": 0.22, "gamma": 0.75})
        self.assertAlmostEqual(rss, 0.0, places=18)
        self.assertAlmostEqual(b, 1.2, places=9)
        self.assertAlmostEqual(math.exp(a), 0.05, places=9)

    def test_single_eps_level_cannot_separate_gamma_from_k(self):
        summary, _ = study(SMALL, True)
        by = {(s["design"], s["parameter"]): s for s in summary}
        self.assertNotEqual(by[("single_eps", "gamma")]["status"], "identifiable_within_grid")
        self.assertNotEqual(by[("single_eps", "k")]["status"], "identifiable_within_grid")
        self.assertEqual(by[("single_eps", "beta")]["status"], "identifiable_within_grid")

    def test_three_eps_levels_bound_gamma(self):
        summary, _ = study(dict(SMALL, n=60), True)
        by = {(s["design"], s["parameter"]): s for s in summary}
        g = by[("three_eps", "gamma")]
        self.assertEqual(g["status"], "identifiable_within_grid")
        self.assertTrue(g["truth_inside_ci"])

    def test_unknown_critical_velocity_widens_beta_interval(self):
        known, _ = study(dict(SMALL, n=60, vcr_grid=[0.20, 0.22, 0.24]), True)
        unk, _ = study(dict(SMALL, n=60, vcr_grid=[0.20, 0.22, 0.24]), False)
        width = lambda rows: [s["ci95_high"] - s["ci95_low"] for s in rows if s["design"] == "three_eps" and s["parameter"] == "beta"][0]
        self.assertGreaterEqual(width(unk), width(known) - 1e-9)

    def test_end_to_end_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        man = run(d, SMALL)
        self.assertTrue(os.path.exists(d + "/identifiability_summary.csv"))
        self.assertAlmostEqual(man["eps_stabilization_check"]["stabilization_factor"], 4.0)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        unittest.main()
