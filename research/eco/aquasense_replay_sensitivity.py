# SPDX-License-Identifier: MIT OR Apache-2.0
"""Replay record, indicator-floor sweep, forecaster comparison and CUSUM tuning on AquaSense-ICS.

Builds on aquasense_closure_replay.py (same folder). Real rows only. Tier A (assumed):
dataset-internal numbers, no field detection limits. Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, unittest
from collections import deque
import aquasense_closure_replay as R

CFG2 = dict(R.CFG, floors_z=[1, 10, 100, 1000, 10000], kinds=["median", "ewma0.1", "ewma0.3", "median_slope"],
            cusum_ks=[0.25, 0.5, 1.0], cusum_hs=[2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 30],
            arl_targets=[1000, 10000], policies=["reset_on_alarm", "leaky"], leak=0.99)


def load_rows(path):
    rows = R.load(path)
    with open(path, newline="") as f:
        chans = [r["attack_channel"] for r in csv.DictReader(f) if r["origin"] == "real"]
    if len(chans) != len(rows):
        raise ValueError("row count mismatch while reading attack_channel")
    for d, c in zip(rows, chans):
        d["achan"] = c
    return rows


def split_parts(rows, splits_path):
    with open(splits_path) as f:
        J = json.load(f)
    if len(rows) != J["n_real_samples"]:
        raise ValueError("real row count differs from splits.json")
    sp = J["chronological"]
    return {k: rows[sp[k]["row_start"]:sp[k]["row_end_exclusive"]] for k in ("train", "val", "test")}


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


def mad(v):
    v = [x for x in v if x is not None]
    if len(v) < 2:
        return None
    m = R.med(v)
    return 1.4826 * R.med([abs(x - m) for x in v])


def subtype(d):
    lab = R.label(d)
    return d["atype"] if lab == "attack" else (d["ftype"] if lab == "fault" else "none")


def coverage_record(part, sc):
    cov, fall = [], []
    for split, rows in part.items():
        S = sc[split]
        info = [any(S[b][i] is not None for b in ("block_temporal", "block_cross", "block_state")) for i in range(len(rows))]
        groups = {}
        for i, d in enumerate(rows):
            groups.setdefault((R.label(d), "all"), []).append(i)
            groups.setdefault((R.label(d), subtype(d)), []).append(i)
        for (lab, sub), idx in sorted(groups.items()):
            for key in ("combined", "block_temporal", "block_cross", "block_state", "block_indicators", "informative"):
                ok = sum(1 for i in idx if (info[i] if key == "informative" else S[key][i] is not None))
                cov.append({"split": split, "label": lab, "subtype": sub, "score": key, "n_rows": len(idx),
                            "scored": ok, "unscored": len(idx) - ok, "fraction": ok / len(idx)})
            if sub == "all":
                miss = sum(1 for i in idx if not info[i] and any(rows[i][c] is None for c in R.CH))
                other = sum(1 for i in idx if not info[i]) - miss
                fall.append({"split": split, "label": lab, "no_informative_block": miss + other,
                             "because_channel_missing": miss, "because_warmup_or_no_cross_no_state": other})
    return cov, fall


def forecast(kind, win, ew):
    if kind == "median":
        return R.med(win)
    if kind.startswith("ewma"):
        return ew
    ys, k = list(win), len(win)
    h = k // 2
    m1, m2 = R.med(ys[:h]), R.med(ys[h:])
    c1, c2 = (h - 1) / 2.0, h + (k - h - 1) / 2.0
    return m2 + (m2 - m1) / (c2 - c1) * (k - c2)


def innov(rows, c, kind, cfg):
    n = len(rows)
    seg = R.segments(rows, cfg["gap_s"])
    out, win = [None] * n, deque(maxlen=cfg["window"])
    alpha = float(kind[4:]) if kind.startswith("ewma") else None
    ew, last_seg, last_t = None, None, None
    for i, d in enumerate(rows):
        if seg[i] != last_seg:
            win.clear(); ew, last_seg, last_t = None, seg[i], None
        x = d[c]
        dt = max(1.0, d["t"] - last_t) if last_t is not None else 1.0
        if x is not None:
            if len(win) >= cfg["min_prior"]:
                out[i] = (x - forecast(kind, win, ew)) / math.sqrt(dt)
            win.append(x)
            if alpha is not None:
                ew = x if ew is None else alpha * x + (1 - alpha) * ew
        last_t = d["t"]
    return out


def lag1(v):
    pairs = [(a, b) for a, b in zip(v, v[1:]) if a is not None and b is not None]
    if len(pairs) < 3:
        return None
    ma, mb = sum(a for a, _ in pairs) / len(pairs), sum(b for _, b in pairs) / len(pairs)
    num = sum((a - ma) * (b - mb) for a, b in pairs)
    den = math.sqrt(sum((a - ma) ** 2 for a, _ in pairs) * sum((b - mb) ** 2 for _, b in pairs))
    return num / den if den > 0 else None


def floor_sweep(part, model, cfg):
    val = part["val"]
    lab = [R.label(d) for d in val]
    base = R.score(val, model)["combined"]
    t0 = R.quantile([s for s, l in zip(base, lab) if l == "clean" and s is not None], 0.99)
    rows = []
    for zf in cfg["floors_z"]:
        P = dict(model["P"]); P["miss_rate"] = 1.0 / zf
        S = R.score(val, dict(model, P=P))["combined"]
        cl = [s for s, l in zip(S, lab) if l == "clean" and s is not None]
        fa = [s for s, l in zip(S, lab) if l == "fault" and s is not None]
        at = [s for s, l in zip(S, lab) if l == "attack" and s is not None]
        t_re = R.quantile(cl, 0.99)
        row = {"indicator_term_for_missing": zf, "threshold_fixed_from_baseline": t0,
               "fpr_clean_fixed": sum(1 for s in cl if s > t0) / max(1, len(cl)),
               "fpr_fault_fixed": sum(1 for s in fa if s > t0) / max(1, len(fa)),
               "tpr_attack_fixed": sum(1 for s in at if s > t0) / max(1, len(at)),
               "threshold_recalibrated_1pct": t_re,
               "tpr_attack_recalibrated": sum(1 for s in at if t_re is not None and s > t_re) / max(1, len(at)),
               "val_clean_rows_with_missing": sum(1 for d, l in zip(val, lab) if l == "clean" and any(d[c] is None for c in R.CH))}
        for ty in sorted({d["atype"] for d in val if d["atype"] != "none"}):
            v = [s for s, d in zip(S, val) if d["atype"] == ty and s is not None]
            row["tpr_fixed_" + ty] = sum(1 for s in v if s > t0) / max(1, len(v))
        rows.append(row)
    f = [r["fpr_clean_fixed"] for r in rows]
    summary = {"max_fpr": max(f), "min_fpr": min(f),
               "ratio_max_over_min": None if min(f) == 0 else max(f) / min(f),
               "hypothesis_gt_2x": None if min(f) == 0 else max(f) / min(f) > 2.0,
               "note": "ratio undefined when the smallest FPR is zero; compare the absolute FPR values"}
    return rows, summary


def forecaster_comparison(part, cfg):
    inn = {s: {k: {c: innov(part[s], c, k, cfg) for c in R.CH} for k in cfg["kinds"]} for s in ("train", "val")}
    segl = {}
    for s in ("train", "val"):
        seg = R.segments(part[s], cfg["gap_s"])
        cnt = {}
        for g in seg:
            cnt[g] = cnt.get(g, 0) + 1
        segl[s] = [cnt[g] for g in seg]
    bucket = lambda n: "<100" if n < 100 else ("100-999" if n < 1000 else ">=1000")
    rows, scale = [], {}
    for k in cfg["kinds"]:
        for c in R.CH:
            vi = inn["val"][k][c]
            cl = [i for i, d in enumerate(part["val"]) if R.label(d) == "clean" and vi[i] is not None]
            cls = set(cl)
            m = mad([vi[i] for i in cl])
            if k == "median":
                scale[c] = m
            row = {"forecaster": k, "channel": c, "n_clean_val": len(cl), "mad_clean_val": m,
                   "lag1_autocorr_clean_val": lag1([vi[i] if i in cls else None for i in range(len(vi))])}
            for b in ("<100", "100-999", ">=1000"):
                row["mad_segment_" + b] = mad([vi[i] for i in cl if bucket(segl["val"][i]) == b])
            dv = [inn[s][k][c][i] for s in ("train", "val") for i, d in enumerate(part[s])
                  if d["atype"] == "drift" and d["achan"] == c and inn[s][k][c][i] is not None]
            row["n_drift_rows"] = len(dv)
            row["drift_effect_median_over_mad"] = (abs(R.med(dv)) / m) if dv and m else None
            rows.append(row)
    paired = []
    rng = random.Random(cfg["seed"])
    for k in cfg["kinds"]:
        if k == "median":
            continue
        diffs = []
        for c in R.CH:
            if not scale.get(c):
                continue
            a, b = inn["val"]["median"][c], inn["val"][k][c]
            for i, d in enumerate(part["val"]):
                if R.label(d) == "clean" and a[i] is not None and b[i] is not None:
                    diffs.append((abs(b[i]) - abs(a[i])) / scale[c])
        if not diffs:
            continue
        blocks = [diffs[i:i + cfg["boot_block"]] for i in range(0, len(diffs), cfg["boot_block"])]
        means = []
        for _ in range(cfg["boot_n"]):
            s = [x for blk in (rng.choice(blocks) for _ in blocks) for x in blk]
            means.append(sum(s) / len(s))
        paired.append({"forecaster_minus_median": k, "n_pairs": len(diffs),
                       "mean_abs_innovation_diff_in_median_mad_units": sum(diffs) / len(diffs),
                       "block_bootstrap_95_low": R.quantile(means, 0.025), "block_bootstrap_95_high": R.quantile(means, 0.975),
                       "direction": "negative means smaller innovations than the median forecaster"})
    return rows, paired


def events(zs, seg, k, h, policy, leak, active=None):
    sp = sn = 0.0
    last, prev, ev, steps = None, False, [], 0
    lam = leak if policy == "leaky" else 1.0
    for i, v in enumerate(zs):
        if seg[i] != last:
            sp = sn = 0.0; last, prev = seg[i], False
        if v is None or (active is not None and not active[i]):
            continue
        steps += 1
        sp, sn = max(0.0, lam * sp + v - k), max(0.0, lam * sn - v - k)
        al = sp > h or sn > h
        if al and not prev:
            ev.append(i)
        prev = al
        if al and policy == "reset_on_alarm":
            sp = sn = 0.0; prev = False
    return ev, steps


def cusum_tuning(part, cfg):
    z, seg, norm = {}, {}, {}
    for c in R.CH:
        tr = innov(part["train"], c, "median", cfg)
        norm[c] = R.norm_fit([v for v, d in zip(tr, part["train"]) if R.label(d) == "clean" and v is not None])
    for s in ("train", "val"):
        seg[s] = R.segments(part[s], cfg["gap_s"])
        z[s] = {c: [R.z(v, norm[c]) for v in innov(part[s], c, "median", cfg)] for c in R.CH}
    active = [R.label(d) == "clean" for d in part["train"]]
    eps = []
    for s in ("train", "val"):
        for a in sorted({d["aid"] for d in part[s] if d["aid"] > 0 and d["atype"] == "drift"}):
            idx = [i for i, d in enumerate(part[s]) if d["aid"] == a]
            ch = part[s][idx[0]]["achan"]
            if ch in R.CH:
                eps.append((s, a, ch, idx[0], idx[-1]))
    rows, ep_rows = [], []
    for k in cfg["cusum_ks"]:
        for pol in cfg["policies"]:
            arl = {}
            for h in cfg["cusum_hs"]:
                ne = st = 0
                for c in R.CH:
                    e, n = events(z["train"][c], seg["train"], k, h, pol, cfg["leak"], active)
                    ne += len(e); st += n
                arl[h] = (ne, st)
            for target in cfg["arl_targets"]:
                pick = next((h for h in cfg["cusum_hs"] if (arl[h][0] == 0 and arl[h][1] >= target) or
                             (arl[h][0] > 0 and arl[h][1] / arl[h][0] >= target)), None)
                row = {"k": k, "policy": pol, "arl0_target_rows": target, "h": pick, "episodes": len(eps)}
                if pick is None:
                    row.update({"arl0_rows_per_false_alarm": None, "arl0_is_lower_bound": None,
                                "detected": None, "median_delay_rows": None})
                    rows.append(row)
                    continue
                ne, st = arl[pick]
                row.update({"arl0_rows_per_false_alarm": st if ne == 0 else st / ne, "arl0_is_lower_bound": ne == 0,
                            "clean_channel_rows_used": st, "false_alarm_events": ne})
                delays = []
                for s, a, ch, i0, i1 in eps:
                    e, _ = events(z[s][ch], seg[s], k, pick, pol, cfg["leak"])
                    first = next((i for i in e if i0 <= i <= i1), None)
                    ep_rows.append({"k": k, "policy": pol, "arl0_target_rows": target, "h": pick, "split": s, "episode": a,
                                    "channel": ch, "rows": i1 - i0 + 1,
                                    "delay_rows": None if first is None else first - i0,
                                    "delay_s": None if first is None else part[s][first]["t"] - part[s][i0]["t"]})
                    if first is not None:
                        delays.append(first - i0)
                row["detected"] = len(delays)
                row["median_delay_rows"] = R.med(delays) if delays else None
                rows.append(row)
    return rows, ep_rows


def run_all(fused, splits, outdir, cfg=CFG2):
    rows = load_rows(fused)
    part = split_parts(rows, splits)
    model = R.fit(part["train"], cfg)
    sc = {s: R.score(part[s], model) for s in part}
    cov, fall = coverage_record(part, sc)
    fl, fl_sum = floor_sweep(part, model, cfg)
    fc, paired = forecaster_comparison(part, cfg)
    cu, ep = cusum_tuning(part, cfg)
    os.makedirs(outdir, exist_ok=True)
    for name, data in (("coverage_record", cov), ("fall_through", fall), ("indicator_floor_sweep", fl),
                       ("forecaster_by_channel", fc), ("forecaster_paired", paired),
                       ("cusum_tuning", cu), ("cusum_episodes", ep)):
        write_csv(os.path.join(outdir, name + ".csv"), data)
    manifest = {"inputs_sha256": {os.path.basename(p): R.sha(p) for p in (fused, splits)},
                "config_sha256": hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest(), "config": cfg,
                "script_sha256": R.sha(__file__), "baseline_script_sha256": R.sha(R.__file__),
                "floor_summary": fl_sum, "tier": "A (assumed); dataset-internal; no field detection limit",
                "not_done": ["test split used only for the coverage record", "no threshold chosen on test"]}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


def synth(n=3000, seed=1):
    r = random.Random(seed)
    rows, lat = [], 0.0
    for i in range(n):
        lat = 0.98 * lat + r.gauss(0, 0.05)
        d = {c: 1.0 + (j + 1) * 0.1 * lat + r.gauss(0, 0.02) for j, c in enumerate(R.CH)}
        d.update({v: 1.0 for v in R.STATE.values()})
        d.update({"t": 1000.0 + i, "atype": "none", "ftype": "none", "aid": 0, "achan": "none"})
        rows.append(d)
    return rows


class Tests(unittest.TestCase):
    def test_slope_forecaster_less_biased_on_ramp(self):
        r = random.Random(2)
        rows = [{"t": float(i), "x": 0.05 * i + r.gauss(0, 0.05)} for i in range(400)]
        for d in rows:
            d.update({c: d["x"] for c in R.CH})
        a = [abs(v) for v in innov(rows, "humidity", "median", CFG2) if v is not None]
        b = [abs(v) for v in innov(rows, "humidity", "median_slope", CFG2) if v is not None]
        self.assertLess(sum(b) / len(b), sum(a) / len(a))

    def test_cusum_arl_grows_with_h_and_shift_is_detected(self):
        r = random.Random(3)
        zs = [r.gauss(0, 1) for _ in range(6000)]
        seg = [0] * 6000
        n3 = len(events(zs, seg, 0.5, 3, "reset_on_alarm", 0.99)[0])
        n8 = len(events(zs, seg, 0.5, 8, "reset_on_alarm", 0.99)[0])
        self.assertGreater(n3, n8)
        shifted = zs[:1000] + [v + 3 for v in zs[1000:1200]] + zs[1200:]
        ev, _ = events(shifted, seg, 0.5, 8, "reset_on_alarm", 0.99)
        self.assertTrue(any(1000 <= i < 1200 for i in ev))

    def test_missing_channel_rows_keep_combined_but_lose_blocks(self):
        rows = synth(600)
        m = R.fit(rows[:400], CFG2)
        for c in R.CH:
            rows[500][c] = None
        part = {"val": rows[400:]}
        cov, fall = coverage_record(part, {"val": R.score(rows[400:], m)})
        pick = lambda key: [c for c in cov if c["score"] == key and c["label"] == "clean" and c["subtype"] == "all"][0]
        self.assertEqual(pick("combined")["fraction"], 1.0)
        self.assertEqual(pick("informative")["unscored"], 1)
        self.assertEqual(fall[0]["because_channel_missing"], 1)

    def test_floor_sweep_missing_rows_follow_floor(self):
        rows = synth(2200, seed=4)
        m = R.fit(rows[:1500], CFG2)
        for i in (1700, 1800, 1900):
            rows[i]["Cl_J7"] = None
        out, summ = floor_sweep({"val": rows[1500:2200]}, m, dict(CFG2, floors_z=[1, 10000]))
        self.assertGreater(out[1]["fpr_clean_fixed"], out[0]["fpr_clean_fixed"])
        self.assertEqual(out[1]["val_clean_rows_with_missing"], 3)

    def test_end_to_end_on_synthetic_files(self):
        import tempfile
        from datetime import datetime
        d = tempfile.mkdtemp()
        rows = synth(3000, seed=5)
        for i in range(2100, 2300):
            rows[i]["atype"], rows[i]["aid"], rows[i]["achan"] = "drift", 1, "Cl_J3"
            rows[i]["Cl_J3"] += 0.002 * (i - 2100)
        cols = ["timestamp", "origin", "attack_id", "attack_channel", "attack_type", "fault_type"] + list(R.CH) + list(R.STATE.values())
        with open(d + "/f.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(cols)
            for x in rows:
                w.writerow([datetime.fromtimestamp(x["t"]).isoformat(sep=" "), "real", x["aid"], x["achan"], x["atype"], x["ftype"]]
                           + [x[c] for c in R.CH] + [x[v] for v in R.STATE.values()])
        spl = {"n_real_samples": 3000, "chronological": {"train": {"row_start": 0, "row_end_exclusive": 1500},
               "val": {"row_start": 1500, "row_end_exclusive": 2500}, "test": {"row_start": 2500, "row_end_exclusive": 3000}}}
        with open(d + "/s.json", "w") as f:
            json.dump(spl, f)
        cfg = dict(CFG2, boot_n=10, floors_z=[1, 10000], kinds=["median", "median_slope"], cusum_ks=[0.5],
                   cusum_hs=[4, 8, 20], arl_targets=[500], policies=["reset_on_alarm"])
        man = run_all(d + "/f.csv", d + "/s.json", d + "/out", cfg)
        self.assertTrue(os.path.exists(d + "/out/cusum_tuning.csv"))
        self.assertEqual(set(man["inputs_sha256"]), {"f.csv", "s.json"})


if __name__ == "__main__":
    if len(sys.argv) == 4:
        run_all(sys.argv[1], sys.argv[2], sys.argv[3])
    else:
        unittest.main()
