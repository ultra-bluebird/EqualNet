# SPDX-License-Identifier: MIT OR Apache-2.0
"""Decision-gate behaviour on simulated corridors: false holds, missed releases and sampling equity.

Uses the supplied scoring rule and its action thresholds from periphyton_risk_model.py (same folder),
and compares the unknown-PFAS rule with two alternatives that never block because of missing data.
Labels only (monitor, sample, review_required, resuspension_blocked): nothing here actuates anything.
SYNTHETIC_SIM throughout; corridors are drawn from declared distributions, not from measurements.
Tier A (assumed). Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, unittest
import periphyton_risk_model as M

CFG = dict(seed=42, n_cases=4000, k_det_values=[0.05, 0.5, 5.0], prevalence=[0.05, 0.3], p_measure=[0.0, 0.5, 1.0],
           unknown_thresholds=[0.05, 0.01], release_det_threshold=0.01)
POLICIES = ("current_unknown_blocks", "unknown_goes_to_review", "unknown_goes_to_sample_request")


def corridors(rng, n, prevalence):
    out = []
    for _ in range(n):
        v = min(1.6, math.exp(rng.gauss(math.log(0.45), 0.4)))
        out.append({"v": v, "tau": 1.5 * v * v * math.exp(rng.gauss(0, 0.25)), "eps": math.exp(rng.gauss(math.log(3.0), 0.6)),
                    "tss": math.exp(rng.gauss(math.log(20.0), 0.7)), "ntu": 0.0,
                    "pfas_true": math.exp(rng.gauss(1.5, 0.7)) if rng.random() < prevalence else 0.0})
        out[-1]["ntu"] = 0.25 * out[-1]["tss"] * math.exp(rng.gauss(0, 0.2))
    return out


def gate(case, measured, p, policy, unknown_thr, known_thr=0.01):
    sc = M.score(case, p)
    pfas = case["pfas_true"] if measured else None
    if pfas is None and policy != "current_unknown_blocks":
        a = M.action(sc["risk"], sc["det"], 0.0, unknown_thr, known_thr)
        if sc["det"] > unknown_thr:
            a = "review_required" if policy == "unknown_goes_to_review" else "sample"
            a = a if M.THRESH[2] >= sc["risk"] else "resuspension_blocked"
        return a, sc
    return M.action(sc["risk"], sc["det"], pfas, unknown_thr, known_thr), sc


def study(cfg=CFG):
    rows = []
    for k in cfg["k_det_values"]:
        p = dict(M.P0, k_det=k)
        for prev in cfg["prevalence"]:
            rng = random.Random("%s|%s|%s" % (cfg["seed"], k, prev))
            cases = corridors(rng, cfg["n_cases"], prev)
            truth = [M.score(c, p)["det"] > cfg["release_det_threshold"] and c["pfas_true"] > 0 for c in cases]
            for pm in cfg["p_measure"]:
                meas = [random.Random("%s|%s|%s|%s|%d" % (cfg["seed"], k, prev, pm, i)).random() < pm for i in range(len(cases))]
                for ut in cfg["unknown_thresholds"]:
                    for pol in POLICIES:
                        acts = [gate(c, m, p, pol, ut, cfg["release_det_threshold"])[0] for c, m in zip(cases, meas)]
                        blocked = [a == "resuspension_blocked" for a in acts]
                        unknown_only = [b and not m and M.score(c, p)["risk"] <= M.THRESH[2] for b, m, c in zip(blocked, meas, cases)]
                        n_true = sum(truth)
                        rows.append({"label": "SYNTHETIC_SIM", "k_det": k, "pfas_prevalence": prev, "share_sites_measuring_pfas": pm,
                                     "unknown_det_threshold": ut, "policy": pol, "cases": len(cases), "true_release_cases": n_true,
                                     "hold_rate": sum(blocked) / len(cases),
                                     "hold_rate_from_unknown_pfas_rule_alone": sum(unknown_only) / len(cases),
                                     "false_hold_rate_among_true_no_release": sum(1 for b, t in zip(blocked, truth) if b and not t) / max(1, len(cases) - n_true),
                                     "missed_release_rate": sum(1 for b, t, a in zip(blocked, truth, acts) if t and a not in ("resuspension_blocked", "review_required")) / max(1, n_true),
                                     "review_or_hold_rate": sum(1 for a in acts if a in ("resuspension_blocked", "review_required")) / len(cases)})
    return rows


def equity(rows):
    out = []
    keys = {(r["k_det"], r["pfas_prevalence"], r["unknown_det_threshold"], r["policy"]) for r in rows}
    for k in sorted(keys):
        sel = {r["share_sites_measuring_pfas"]: r for r in rows if (r["k_det"], r["pfas_prevalence"], r["unknown_det_threshold"], r["policy"]) == k}
        if 0.0 in sel and 1.0 in sel:
            out.append({"label": "SYNTHETIC_SIM", "k_det": k[0], "pfas_prevalence": k[1], "unknown_det_threshold": k[2], "policy": k[3],
                        "hold_rate_if_no_site_measures": sel[0.0]["hold_rate"], "hold_rate_if_every_site_measures": sel[1.0]["hold_rate"],
                        "extra_holds_caused_by_not_measuring": sel[0.0]["hold_rate"] - sel[1.0]["hold_rate"],
                        "false_hold_rate_no_measuring": sel[0.0]["false_hold_rate_among_true_no_release"],
                        "false_hold_rate_all_measuring": sel[1.0]["false_hold_rate_among_true_no_release"]})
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


def run(outdir, cfg=CFG):
    os.makedirs(outdir, exist_ok=True)
    rows = study(cfg)
    write_csv(os.path.join(outdir, "gate_outcomes.csv"), rows)
    write_csv(os.path.join(outdir, "gate_sampling_equity.csv"), equity(rows))
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump({"label": "SYNTHETIC_SIM", "config": cfg, "script_sha256": h.hexdigest(), "actuates": False,
                   "tier": "A (assumed); no field data"}, f, indent=1)
    return rows


SMALL = dict(CFG, n_cases=800)


class Tests(unittest.TestCase):
    def test_default_rate_constant_rarely_reaches_unknown_pfas_threshold(self):
        rows = [r for r in study(dict(SMALL, k_det_values=[0.05], prevalence=[0.3], p_measure=[0.0], unknown_thresholds=[0.05]))
                if r["policy"] == "current_unknown_blocks"]
        self.assertEqual(rows[0]["hold_rate_from_unknown_pfas_rule_alone"], 0.0)

    def test_larger_rate_constant_makes_unknown_rule_fire_and_penalize_non_measuring_sites(self):
        rows = study(dict(SMALL, k_det_values=[5.0], prevalence=[0.05], p_measure=[0.0, 1.0], unknown_thresholds=[0.05]))
        eq = [e for e in equity(rows) if e["policy"] == "current_unknown_blocks"][0]
        self.assertGreater(eq["false_hold_rate_no_measuring"], eq["false_hold_rate_all_measuring"])
        cur = {(r["share_sites_measuring_pfas"]): r for r in rows if r["policy"] == "current_unknown_blocks"}
        self.assertGreater(cur[0.0]["hold_rate_from_unknown_pfas_rule_alone"], 0.0)
        self.assertEqual(cur[1.0]["hold_rate_from_unknown_pfas_rule_alone"], 0.0)

    def test_alternative_policies_never_block_because_of_missing_data(self):
        rows = study(dict(SMALL, k_det_values=[5.0], prevalence=[0.05], p_measure=[0.0], unknown_thresholds=[0.05]))
        for r in rows:
            if r["policy"] != "current_unknown_blocks":
                self.assertEqual(r["hold_rate_from_unknown_pfas_rule_alone"], 0.0)

    def test_measured_sites_have_no_false_hold_from_unknown_rule(self):
        p = dict(M.P0, k_det=5.0)
        case = dict(v=0.252, tau=0.1, eps=0.0, tss=1.0, ntu=1.0, pfas_true=0.0)
        a, sc = gate(case, True, p, "current_unknown_blocks", 0.05)
        self.assertGreater(sc["det"], 0.05)
        self.assertLess(sc["risk"], 0.7)
        self.assertEqual(a, "review_required")
        b, _ = gate(case, False, p, "current_unknown_blocks", 0.05)
        self.assertEqual(b, "resuspension_blocked")

    def test_rows_are_proper_rates_and_end_to_end(self):
        import tempfile
        d = tempfile.mkdtemp()
        rows = run(d, dict(SMALL, k_det_values=[0.5], prevalence=[0.3], p_measure=[0.0, 1.0], unknown_thresholds=[0.05], n_cases=300))
        for r in rows:
            for k in ("hold_rate", "missed_release_rate", "false_hold_rate_among_true_no_release", "review_or_hold_rate"):
                self.assertTrue(0.0 <= r[k] <= 1.0)
        self.assertTrue(os.path.exists(d + "/gate_sampling_equity.csv"))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        unittest.main()
