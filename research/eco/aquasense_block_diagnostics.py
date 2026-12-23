# SPDX-License-Identifier: MIT OR Apache-2.0
"""Block diagnostics on AquaSense-ICS: cross-channel subset models, unseen simulation states,
replay detectability, and attack-versus-fault separability.

Builds on aquasense_closure_replay.py and aquasense_replay_sensitivity.py (same folder).
Real rows only. Tier A (assumed): dataset-internal numbers, no field detection limits.
Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, unittest
from collections import deque
import aquasense_closure_replay as R
import aquasense_replay_sensitivity as S

CFG3 = dict(S.CFG2, mags=[0.5, 1, 2, 4, 8], inj_len=200, inj_hist=60, repeat_window=8, feat_window=30,
            loso_min_rows=30, z_flag=3.0)
BLOCKS = ("combined", "block_temporal", "block_cross", "block_state", "block_indicators")


def load_full(path):
    rows = S.load_rows(path)
    with open(path, newline="") as f:
        sims = [R.num(r.get("sim_state_h")) for r in csv.DictReader(f) if r["origin"] == "real"]
    for d, s in zip(rows, sims):
        d["sim"] = s
    return rows


def auc(pos, neg):
    if not pos or not neg:
        return None
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg])
    ranks, i = [0.0] * len(allv), 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        for k in range(i, j + 1):
            ranks[k] = (i + j) / 2 + 1
        i = j + 1
    rp = sum(r for r, (v, l) in zip(ranks, allv) if l == 1)
    return (rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def fit_ridge(rows, c, preds, lam):
    ok = lambda d: d[c] is not None and all(d[k] is not None for k in preds)
    X = [[d[k] for k in preds] + [d[c]] for d in rows if ok(d)]
    if len(X) < 50 or not preds:
        return None
    p = len(preds)
    mu = [sum(r[j] for r in X) / len(X) for j in range(p + 1)]
    sd = [max(math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X) / (len(X) - 1)), 1e-12) for j in range(p + 1)]
    Z = [[(r[j] - mu[j]) / sd[j] for j in range(p + 1)] for r in X]
    A = [[sum(r[i] * r[j] for r in Z) + (lam if i == j else 0.0) for j in range(p)] for i in range(p)]
    B = [sum(r[i] * r[p] for r in Z) for i in range(p)]
    m = {"preds": list(preds), "mu": mu, "sd": sd, "w": R.solve(A, B)}
    m["norm"] = R.norm_fit([d[c] - _pred(m, d) for d in rows if ok(d)])
    return m


def _pred(m, d):
    zz = [(d[k] - m["mu"][j]) / m["sd"][j] for j, k in enumerate(m["preds"])]
    return sum(w * v for w, v in zip(m["w"], zz)) * m["sd"][-1] + m["mu"][-1]


def cross_scores(rows, fit_rows, cfg, mode, cache):
    out = {c: [None] * len(rows) for c in R.CH}
    for c in R.CH:
        others = [k for k in R.CH if k != c]
        for i, d in enumerate(rows):
            if d[c] is None:
                continue
            avail = tuple(k for k in others if d[k] is not None)
            if not avail or (mode == "strict" and len(avail) < len(others)):
                continue
            key = (c, avail)
            if key not in cache:
                cache[key] = fit_ridge(fit_rows, c, avail, cfg["ridge"])
            m = cache[key]
            if m is not None:
                out[c][i] = R.z(d[c] - _pred(m, d), m["norm"])
    return out


def rowmax(cs, n):
    out = [None] * n
    for v in cs.values():
        for i, x in enumerate(v):
            if x is not None and (out[i] is None or abs(x) > out[i]):
                out[i] = abs(x)
    return out


def top_direction(rows):
    X = [[d[c] for c in R.CH] for d in rows if all(d[c] is not None for c in R.CH)]
    n, p = len(X), len(R.CH)
    mu = [sum(r[j] for r in X) / n for j in range(p)]
    sd = [max(math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X) / (n - 1)), 1e-12) for j in range(p)]
    C = [[sum((r[i] - mu[i]) * (r[j] - mu[j]) for r in X) / ((n - 1) * sd[i] * sd[j]) for j in range(p)] for i in range(p)]
    u = [1.0] * p
    for _ in range(200):
        v = [sum(C[i][j] * u[j] for j in range(p)) for i in range(p)]
        nv = math.sqrt(sum(x * x for x in v))
        u = [x / nv for x in v]
    return u if sum(u) >= 0 else [-x for x in u]


def longest_clean(rows):
    best, run, start = (0, 0), 0, 0
    for i, ok in enumerate([R.label(d) == "clean" and all(d[c] is not None for c in R.CH) for d in rows] + [False]):
        if ok:
            if run == 0:
                start = i
            run += 1
        else:
            if run > best[1]:
                best = (start, run)
            run = 0
    return best


def injection_study(part, model, cfg):
    val, cache = part["val"], {}
    fit_rows = [d for d in part["train"] if R.label(d) == "clean"]
    lab = [R.label(d) for d in val]
    start, run = longest_clean(val)
    h, L = cfg["inj_hist"], cfg["inj_len"]
    if run < h + L:
        return [], [], {"status": "insufficient_clean_stretch"}
    u, sdv, rng = top_direction(fit_rows), model["P"]["sd"], random.Random(cfg["seed"])
    thr = {}
    for mode in ("strict", "subset"):
        rm = rowmax(cross_scores(val, fit_rows, cfg, mode, cache), len(val))
        thr[mode] = R.quantile([s for s, l in zip(rm, lab) if l == "clean" and s is not None], 0.99)
    tt = R.score(val, model)["block_temporal"]
    thr["temporal"] = R.quantile([s for s, l in zip(tt, lab) if l == "clean" and s is not None], 0.99)
    rows = []
    for kind, c in [("single", c) for c in R.CH] + [("common", "all")]:
        for m in cfg["mags"]:
            for miss in (False, True):
                sl = [dict(d) for d in val[start:start + h + L]]
                for j in range(h, len(sl)):
                    if kind == "single":
                        sl[j][c] += m * sdv[c]
                    else:
                        for k, ch in enumerate(R.CH):
                            sl[j][ch] += m * math.sqrt(len(R.CH)) * u[k] * sdv[ch]
                    if miss:
                        sl[j][rng.choice([x for x in R.CH if x != c])] = None
                st = R.score(sl, model)["block_temporal"][h:]
                for mode in ("strict", "subset"):
                    rm = rowmax(cross_scores(sl, fit_rows, cfg, mode, cache), len(sl))[h:]
                    sc = [x for x in rm if x is not None]
                    rows.append({"kind": kind, "channel": c, "magnitude_sd": m, "predictor_missing_trial": miss, "cross_model": mode,
                                 "cross_scored_fraction": len(sc) / len(rm),
                                 "median_cross_rowmax_z": R.med(sc) if sc else None,
                                 "tpr_cross": sum(1 for x in sc if x > thr[mode]) / max(1, len(sc)),
                                 "tpr_temporal": sum(1 for x in st if x is not None and x > thr["temporal"]) / max(1, len(st))})
    summ = []
    for m in cfg["mags"]:
        pick = lambda kind: [r["median_cross_rowmax_z"] for r in rows if r["kind"] == kind and r["magnitude_sd"] == m
                             and not r["predictor_missing_trial"] and r["cross_model"] == "strict" and r["median_cross_rowmax_z"] is not None]
        s, cm = pick("single"), pick("common")
        sm = sum(s) / len(s) if s else None
        summ.append({"magnitude_sd": m, "single_channel_mean_median_rowmax": sm, "common_mode_median_rowmax": cm[0] if cm else None,
                     "ratio_common_over_single": (cm[0] / sm) if cm and sm else None})
    return rows, summ, {"thresholds": thr, "common_mode_direction": u}


def state_transfer(part, cfg):
    tr_states = {d["sim"] for d in part["train"] if d["sim"] is not None}
    res = lambda d, c: None if (d[c] is None or d[R.STATE[c]] is None or d["sim"] is None) else d[c] - d[R.STATE[c]]
    norms = {c: R.norm_fit([res(d, c) for d in part["train"] if R.label(d) == "clean" and res(d, c) is not None]) for c in R.WQ}
    out, loso, pooled = [], [], {}
    for split, rows in part.items():
        by = {}
        for d in rows:
            if R.label(d) == "clean" and d["sim"] is not None:
                by.setdefault(d["sim"], []).append(d)
        for s, ds in sorted(by.items()):
            for c in R.WQ:
                v = [res(d, c) for d in ds if res(d, c) is not None]
                zz = [R.z(x, norms[c]) for x in v]
                out.append({"split": split, "state": s, "seen_in_train": s in tr_states, "channel": c, "n_clean": len(v),
                            "distinct_residual_values": len(set(round(x, 9) for x in v)), "median_residual": R.med(v) if v else None,
                            "mad_residual": S.mad(v), "fraction_abs_z_gt_flag_with_train_norm": sum(1 for x in zz if abs(x) > cfg["z_flag"]) / max(1, len(zz))})
            pooled.setdefault(s, []).extend(ds)
    for s, ds in sorted(pooled.items()):
        others = [d for t, x in pooled.items() if t != s for d in x]
        for c in R.WQ:
            v = [res(d, c) for d in ds if res(d, c) is not None]
            o = [res(d, c) for d in others if res(d, c) is not None]
            if len(v) < cfg["loso_min_rows"] or len(o) < 50:
                loso.append({"held_out_state": s, "channel": c, "n_clean": len(v), "status": "too_few_rows"})
                continue
            p = R.norm_fit(o)
            own = R.norm_fit(v)
            loso.append({"held_out_state": s, "channel": c, "n_clean": len(v), "mad_ratio_heldout_over_others": (S.mad(v) or 0.0) / p[1],
                         "fraction_abs_z_gt_flag_others_norm": sum(1 for x in v if abs(R.z(x, p)) > cfg["z_flag"]) / len(v),
                         "fraction_abs_z_gt_flag_own_norm": sum(1 for x in v if abs(R.z(x, own)) > cfg["z_flag"]) / len(v)})
    return out, loso


def episodes_of(rows):
    eps = []
    for a in sorted({d["aid"] for d in rows if d["aid"] > 0}):
        idx = [i for i, d in enumerate(rows) if d["aid"] == a]
        eps.append((a, idx[0], idx[-1], rows[idx[0]]["atype"], rows[idx[0]]["achan"]))
    return eps


def replay_blocks(part, model):
    sc = {s: R.score(part[s], model) for s in part}
    lab = [R.label(d) for d in part["val"]]
    thr = {b: R.quantile([x for x, l in zip(sc["val"][b], lab) if l == "clean" and x is not None], 0.99) for b in BLOCKS}
    out = []
    for s, rows in part.items():
        for a, i0, i1, ty, ch in episodes_of(rows):
            for b in BLOCKS:
                v = sc[s][b][i0:i1 + 1]
                sc_n = [x for x in v if x is not None]
                first = next((j for j, x in enumerate(v) if x is not None and x > thr[b]), None)
                out.append({"split": s, "episode": a, "attack_type": ty, "channel": ch, "rows": i1 - i0 + 1, "block": b,
                            "threshold_locked_from_val_clean_99pct": thr[b], "scored_fraction": len(sc_n) / len(v),
                            "detected_fraction_of_scored": sum(1 for x in sc_n if x > thr[b]) / max(1, len(sc_n)),
                            "first_detection_delay_rows": first, "first_detection_delay_s": None if first is None else rows[i0 + first]["t"] - rows[i0]["t"]})
    return out


def repeat_diagnostic(part, cfg):
    allrows = [d for s in ("train", "val", "test") for d in part[s]]
    off, o = {}, 0
    for s in ("train", "val", "test"):
        off[s] = o; o += len(part[s])
    w, out = cfg["repeat_window"], []
    for s in ("train", "val", "test"):
        for a, i0, i1, ty, ch in episodes_of(part[s]):
            if ch not in R.CH:
                continue
            g0, g1 = off[s] + i0, off[s] + i1
            win = [None] * len(allrows)
            for i in range(w - 1, len(allrows)):
                seg = [allrows[j][ch] for j in range(i - w + 1, i + 1)]
                if all(x is not None for x in seg) and allrows[i]["t"] - allrows[i - w + 1]["t"] < 2 * w:
                    win[i] = tuple(round(x, 6) for x in seg)
            earlier = {x for x in win[:g0] if x is not None}
            inside = [win[i] for i in range(g0 + w - 1, g1 + 1) if win[i] is not None]
            c0 = max(g0 - 200, w)
            ctrl_set = {x for x in win[:c0] if x is not None}
            ctrl = [win[i] for i in range(c0, g0) if win[i] is not None and R.label(allrows[i]) == "clean"]
            out.append({"split": s, "episode": a, "attack_type": ty, "channel": ch, "windows_inside": len(inside),
                        "fraction_exact_repeat_of_earlier_data": sum(1 for x in inside if x in earlier) / max(1, len(inside)),
                        "control_windows": len(ctrl), "control_fraction_repeat": sum(1 for x in ctrl if x in ctrl_set) / max(1, len(ctrl))})
    return out


def rolling_var(zs, w, minn=10):
    win, out = deque(maxlen=w), []
    for v in zs:
        win.append(v)
        x = [a for a in win if a is not None]
        if len(x) < minn:
            out.append(None); continue
        m = sum(x) / len(x)
        out.append(sum((a - m) ** 2 for a in x) / (len(x) - 1))
    return out


def frozen_run(rows, c):
    out, run, last = [], 0, None
    for d in rows:
        x = d[c]
        run = run + 1 if (x is not None and last is not None and x == last) else 0
        out.append(run); last = x
    return out


def feature_table(rows, norms, base_var, cfg):
    zs = {c: [R.z(v, norms[c]) for v in S.innov(rows, c, "median", cfg)] for c in R.CH}
    rv = {c: rolling_var(zs[c], cfg["feat_window"]) for c in R.CH}
    fr = {c: frozen_run(rows, c) for c in R.CH}
    F = {k: [] for k in ("var_ratio_max", "var_ratio_median", "abs_z_max", "n_channels_abs_z_gt_flag", "frozen_run_max")}
    for i in range(len(rows)):
        vr = [rv[c][i] / base_var[c] for c in R.CH if rv[c][i] is not None]
        az = [abs(zs[c][i]) for c in R.CH if zs[c][i] is not None]
        F["var_ratio_max"].append(max(vr) if vr else None)
        F["var_ratio_median"].append(R.med(vr) if vr else None)
        F["abs_z_max"].append(max(az) if az else None)
        F["n_channels_abs_z_gt_flag"].append(sum(1 for a in az if a > cfg["z_flag"]) if az else None)
        F["frozen_run_max"].append(max(fr[c][i] for c in R.CH))
    return F


def separability(part, cfg):
    norms, base = {}, {}
    for c in R.CH:
        tr = S.innov(part["train"], c, "median", cfg)
        cl = [v for v, d in zip(tr, part["train"]) if R.label(d) == "clean" and v is not None]
        norms[c] = R.norm_fit(cl)
        zc = [R.z(v, norms[c]) for v in cl]
        mu = sum(zc) / len(zc)
        base[c] = max(sum((x - mu) ** 2 for x in zc) / (len(zc) - 1), 1e-9)
    feats = {s: feature_table(part[s], norms, base, cfg) for s in part}
    labs = {s: [R.label(d) for d in part[s]] for s in part}
    out = []
    for f in feats["val"]:
        t = R.quantile([x for x, l in zip(feats["val"][f], labs["val"]) if l == "clean" and x is not None], 0.99)
        for s, rows in part.items():
            v = feats[s][f]
            g = lambda L: [x for x, l in zip(v, labs[s]) if l == L and x is not None]
            hit = lambda xs: sum(1 for x in xs if x > t) / max(1, len(xs))
            row = {"feature": f, "split": s, "threshold_val_clean_99pct": t,
                   "auroc_attack_vs_fault": auc(g("attack"), g("fault")), "auroc_attack_vs_clean": auc(g("attack"), g("clean")),
                   "auroc_fault_vs_clean": auc(g("fault"), g("clean")), "rate_attack": hit(g("attack")),
                   "rate_clean": hit(g("clean")), "rate_fault": hit(g("fault"))}
            for ty in sorted({d["atype"] for d in rows if d["atype"] != "none"}):
                row["rate_attack_" + ty] = hit([x for x, d in zip(v, rows) if d["atype"] == ty and x is not None])
            for ty in sorted({d["ftype"] for d in rows if d["ftype"] != "none"}):
                row["rate_fault_" + ty] = hit([x for x, d in zip(v, rows) if d["ftype"] == ty and x is not None])
            out.append(row)
    return out


def run_all2(fused, splits, outdir, cfg=CFG3):
    rows = load_full(fused)
    part = S.split_parts(rows, splits)
    model = R.fit(part["train"], cfg)
    inj, summ, meta = injection_study(part, model, cfg)
    st, loso = state_transfer(part, cfg)
    os.makedirs(outdir, exist_ok=True)
    for name, data in (("cross_injection", inj), ("cross_injection_summary", summ), ("state_transfer", st), ("state_leave_one_out", loso),
                       ("replay_episodes_by_block", replay_blocks(part, model)), ("replay_exact_repeat", repeat_diagnostic(part, cfg)),
                       ("attack_fault_separability", separability(part, cfg))):
        S.write_csv(os.path.join(outdir, name + ".csv"), data)
    manifest = {"inputs_sha256": {os.path.basename(p): R.sha(p) for p in (fused, splits)},
                "config_sha256": hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest(), "config": cfg,
                "script_sha256": R.sha(__file__), "injection_meta": meta, "tier": "A (assumed); dataset-internal; no field detection limit",
                "not_done": ["state_leave_one_out pools clean rows of all splits and is descriptive only, no threshold chosen from it",
                             "replay and separability thresholds are locked from val clean rows"]}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


def synth(n=3000, seed=1):
    rows = S.synth(n, seed)
    for i, d in enumerate(rows):
        d["sim"] = float(1 + (i * 4) // n)
        for c, e in R.STATE.items():
            d[e] = 1.0 + 0.0 * i
    return rows


class Tests(unittest.TestCase):
    def test_subset_model_fills_missing_predictor_rows(self):
        rows = synth(1700)
        fit_rows, val = rows[:1500], [dict(d) for d in rows[1500:]]
        val[10]["humidity"] = None
        a = cross_scores(val, fit_rows, CFG3, "strict", {})["tds_value"][10]
        b = cross_scores(val, fit_rows, CFG3, "subset", {})["tds_value"][10]
        self.assertIsNone(a)
        self.assertIsNotNone(b)

    def test_common_mode_shift_is_quieter_than_single_channel_shift(self):
        rows = synth(1700, seed=2)
        fit_rows, val, cache = rows[:1500], rows[1500:], {}
        u, sd = top_direction(fit_rows), {c: S.mad([d[c] for d in fit_rows]) for c in R.CH}
        common, single = [dict(d) for d in val], [dict(d) for d in val]
        for d in common:
            for k, c in enumerate(R.CH):
                d[c] += 6 * math.sqrt(len(R.CH)) * u[k] * sd[c]
        for d in single:
            d["Cl_J3"] += 6 * sd["Cl_J3"]
        rc = R.med([x for x in rowmax(cross_scores(common, fit_rows, CFG3, "strict", cache), len(val)) if x is not None])
        rs = R.med([x for x in rowmax(cross_scores(single, fit_rows, CFG3, "strict", cache), len(val)) if x is not None])
        self.assertLess(rc, rs)

    def test_state_transfer_flags_unseen_states(self):
        rows = synth(2000, seed=3)
        part = {"train": rows[:500], "val": rows[500:1500], "test": rows[1500:]}
        for d in part["train"]:
            d["sim"] = 1.0
        for d in part["val"]:
            d["sim"] = 2.0 if d["t"] < 1900 else 3.0
        for d in part["test"]:
            d["sim"] = 3.0
        out, loso = state_transfer(part, dict(CFG3, loso_min_rows=30))
        self.assertTrue(all(not r["seen_in_train"] for r in out if r["state"] == 3.0))
        self.assertTrue(any("mad_ratio_heldout_over_others" in r for r in loso))

    def test_exact_repeat_found_for_copied_segment(self):
        rows = synth(1200, seed=4)
        for i in range(40):
            rows[900 + i]["humidity"] = rows[100 + i]["humidity"]
            rows[900 + i]["atype"], rows[900 + i]["aid"], rows[900 + i]["achan"] = "replay", 1, "humidity"
        out = repeat_diagnostic({"train": rows[:800], "val": rows[800:1000], "test": rows[1000:]}, CFG3)
        r = [x for x in out if x["split"] == "val"][0]
        self.assertGreater(r["fraction_exact_repeat_of_earlier_data"], 0.9)
        self.assertEqual(r["control_fraction_repeat"], 0.0)

    def test_variance_feature_separates_white_noise_fault_from_clean(self):
        rows = synth(2400, seed=5)
        rr = random.Random(9)
        for i in range(1800, 2000):
            for c in R.CH:
                rows[i][c] += rr.gauss(0, 0.2)
            rows[i]["ftype"] = "white_noise"
        part = {"train": rows[:1200], "val": rows[1200:2200], "test": rows[2200:]}
        out = separability(part, dict(CFG3, feat_window=30))
        r = [x for x in out if x["feature"] == "var_ratio_median" and x["split"] == "val"][0]
        self.assertGreater(r["auroc_fault_vs_clean"], 0.9)
        self.assertGreater(r["rate_fault"], r["rate_clean"])
        self.assertEqual(auc([1, 2], [2, 3]), 0.125)

    def test_end_to_end_on_synthetic_files(self):
        import tempfile
        from datetime import datetime
        d = tempfile.mkdtemp()
        rows = synth(3000, seed=6)
        for i in range(2100, 2160):
            rows[i]["atype"], rows[i]["aid"], rows[i]["achan"] = "replay", 1, "humidity"
            rows[i]["humidity"] = rows[i - 1000]["humidity"]
        cols = (["timestamp", "origin", "attack_id", "attack_channel", "attack_type", "fault_type", "sim_state_h"] + list(R.CH) + list(R.STATE.values()))
        with open(d + "/f.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(cols)
            for x in rows:
                w.writerow([datetime.fromtimestamp(x["t"]).isoformat(sep=" "), "real", x["aid"], x["achan"], x["atype"], x["ftype"], x["sim"]]
                           + [x[c] for c in R.CH] + [x[v] for v in R.STATE.values()])
        spl = {"n_real_samples": 3000, "chronological": {"train": {"row_start": 0, "row_end_exclusive": 1500},
               "val": {"row_start": 1500, "row_end_exclusive": 2500}, "test": {"row_start": 2500, "row_end_exclusive": 3000}}}
        with open(d + "/s.json", "w") as f:
            json.dump(spl, f)
        man = run_all2(d + "/f.csv", d + "/s.json", d + "/out", dict(CFG3, mags=[4]))
        for name in ("cross_injection", "state_transfer", "replay_exact_repeat", "attack_fault_separability"):
            self.assertTrue(os.path.exists(d + "/out/" + name + ".csv"))
        self.assertEqual(set(man["inputs_sha256"]), {"f.csv", "s.json"})


if __name__ == "__main__":
    if len(sys.argv) == 4:
        run_all2(sys.argv[1], sys.argv[2], sys.argv[3])
    else:
        unittest.main()
