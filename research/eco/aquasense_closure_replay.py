# SPDX-License-Identifier: MIT OR Apache-2.0
"""AquaSense-ICS dual-closure replay. Tier A (assumed) only; no field detection limits.

Reads fused_data.csv (real rows only) and splits.json. Fits on train clean rows, picks
thresholds on val clean rows at fixed false-positive rates, evaluates test once with
locked thresholds, and runs a labelled SYNTHETIC_SIM injection sweep. Standard library only.
"""
import csv, json, math, hashlib, random, sys, os, unittest
from datetime import datetime
from collections import deque

WQ = ("Cl_J3", "TURB_J3", "Cl_J7", "TURB_J7")
AUX = ("temperature", "humidity", "gas_resistance", "tds_value")
CH = WQ + AUX
STATE = {"Cl_J3": "Cl_J3_epanet", "TURB_J3": "TURB_J3_epanet", "Cl_J7": "Cl_J7_epanet", "TURB_J7": "TURB_J7_epanet"}
CFG = {"gap_s": 60, "window": 30, "min_prior": 5, "cusum_k": 0.5, "ridge": 1.0,
       "fprs": [0.001, 0.01, 0.05], "boot_block": 200, "boot_n": 200, "seed": 42,
       "sweep_mags": [0.5, 1, 2, 4, 8, 16], "sweep_len": 300, "sweep_hist": 60}


def num(s):
    if s is None or s == "":
        return None
    v = float(s)
    return v if math.isfinite(v) else None


def load(path):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            if r["origin"] != "real":
                continue
            d = {c: num(r.get(c)) for c in CH}
            d.update({v: num(r.get(v)) for v in STATE.values()})
            d["t"] = datetime.fromisoformat(r["timestamp"]).timestamp()
            d["atype"] = r["attack_type"]
            d["ftype"] = r["fault_type"]
            d["aid"] = int(float(r["attack_id"]))
            rows.append(d)
    return rows


def label(d):
    return "attack" if d["atype"] != "none" else ("fault" if d["ftype"] != "none" else "clean")


def med(v):
    s = sorted(v); n = len(s)
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def norm_fit(v):
    v = [x for x in v if x is not None]
    if len(v) < 2:
        return (0.0, 1.0, 0)
    m = med(v)
    mad = 1.4826 * med([abs(x - m) for x in v])
    mu = sum(v) / len(v)
    sd = math.sqrt(sum((x - mu) ** 2 for x in v) / (len(v) - 1))
    return (m, max(mad, 0.1 * sd, 1e-9), len(v))


def z(x, p):
    return None if x is None else (x - p[0]) / p[1]


def solve(a, b):
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def segments(rows, gap):
    seg, out, prev = 0, [], None
    for d in rows:
        if prev is not None and d["t"] - prev > gap:
            seg += 1
        out.append(seg)
        prev = d["t"]
    return out


def ridge_fit(rows, clean, lam):
    models = {}
    for c in CH:
        oth = [k for k in CH if k != c]
        X = [[d[k] for k in oth] + [d[c]] for d, ok in zip(rows, clean) if ok and all(d[k] is not None for k in CH)]
        if len(X) < 50:
            models[c] = None
            continue
        mu = [sum(r[j] for r in X) / len(X) for j in range(len(oth) + 1)]
        sd = [max(math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X) / (len(X) - 1)), 1e-12) for j in range(len(oth) + 1)]
        Z = [[(r[j] - mu[j]) / sd[j] for j in range(len(oth) + 1)] for r in X]
        p = len(oth)
        A = [[sum(r[i] * r[j] for r in Z) + (lam if i == j else 0.0) for j in range(p)] for i in range(p)]
        B = [sum(r[i] * r[p] for r in Z) for i in range(p)]
        models[c] = {"oth": oth, "mu": mu, "sd": sd, "w": solve(A, B)}
    return models


def raw_terms(rows, ridge, cfg):
    n = len(rows)
    seg = segments(rows, cfg["gap_s"])
    T = {}
    for c in CH:
        temp, frozen = [None] * n, [0] * n
        win, last_seg, last_val, run, last_t = deque(maxlen=cfg["window"]), None, None, 0, None
        for i, d in enumerate(rows):
            if seg[i] != last_seg:
                win.clear(); last_seg, last_val, run, last_t = seg[i], None, 0, None
            x = d[c]
            dt = max(1.0, d["t"] - last_t) if last_t is not None else 1.0
            if x is not None:
                if len(win) >= cfg["min_prior"]:
                    temp[i] = (x - med(win)) / math.sqrt(dt)
                run = run + 1 if (last_val is not None and x == last_val) else 0
                frozen[i] = run
                win.append(x); last_val = x
            else:
                run, last_val = 0, None
            last_t = d["t"]
        T["temp:" + c], T["frozen:" + c] = temp, frozen
        m = ridge.get(c)
        cross = [None] * n
        if m:
            for i, d in enumerate(rows):
                if d[c] is not None and all(d[k] is not None for k in m["oth"]):
                    zz = [(d[k] - m["mu"][j]) / m["sd"][j] for j, k in enumerate(m["oth"])]
                    pred = sum(w * v for w, v in zip(m["w"], zz)) * m["sd"][-1] + m["mu"][-1]
                    cross[i] = d[c] - pred
        T["cross:" + c] = cross
        if c in STATE:
            T["state:" + c] = [None if (d[c] is None or d[STATE[c]] is None) else d[c] - d[STATE[c]] for d in rows]
    T["miss"] = [sum(1 for c in CH if d[c] is None) for d in rows]
    T["seg"] = seg
    return T


def cusum(zs, seg, k):
    out, sp, sn, last = [None] * len(zs), 0.0, 0.0, None
    for i, v in enumerate(zs):
        if seg[i] != last:
            sp = sn = 0.0; last = seg[i]
        if v is None:
            continue
        sp, sn = max(0.0, sp + v - k), max(0.0, sn - v - k)
        out[i] = max(sp, sn)
    return out


def fit(rows, cfg):
    clean = [label(d) == "clean" for d in rows]
    ridge = ridge_fit(rows, clean, cfg["ridge"])
    T = raw_terms(rows, ridge, cfg)
    P, sel = {}, [i for i, ok in enumerate(clean) if ok]
    for k, v in T.items():
        if k.split(":")[0] in ("temp", "cross", "state"):
            P[k] = norm_fit([v[i] for i in sel])
    for c in CH:
        zs = [z(x, P["temp:" + c]) for x in T["temp:" + c]]
        P["cusum:" + c] = norm_fit([cusum(zs, T["seg"], cfg["cusum_k"])[i] for i in sel])
        fr = sorted(T["frozen:" + c][i] for i in sel)
        P["frozen:" + c] = max(2.0, fr[int(0.999 * (len(fr) - 1))]) if fr else 2.0
    P["miss_rate"] = max(sum(1 for i in sel if T["miss"][i] > 0) / max(1, len(sel)), 1.0 / max(1, len(sel)))
    P["sd"] = {c: max(norm_fit([rows[i][c] for i in sel])[1], 1e-9) for c in CH}
    return {"ridge": ridge, "P": P, "cfg": cfg}


def score(rows, model):
    cfg, P = model["cfg"], model["P"]
    T = raw_terms(rows, model["ridge"], cfg)
    n = len(rows)
    terms = {}
    for c in CH:
        zt = [z(x, P["temp:" + c]) for x in T["temp:" + c]]
        terms["temp:" + c] = zt
        cu = cusum(zt, T["seg"], cfg["cusum_k"])
        terms["cusum:" + c] = [z(x, P["cusum:" + c]) for x in cu]
        terms["cross:" + c] = [z(x, P["cross:" + c]) for x in T["cross:" + c]]
        if c in STATE:
            terms["state:" + c] = [z(x, P["state:" + c]) for x in T["state:" + c]]
        terms["frozen:" + c] = [r / P["frozen:" + c] for r in T["frozen:" + c]]
    terms["miss"] = [(1.0 / P["miss_rate"]) if m > 0 else 0.0 for m in T["miss"]]

    def agg(pred):
        out = [None] * n
        for k, v in terms.items():
            if not pred(k):
                continue
            for i, x in enumerate(v):
                if x is not None:
                    a = abs(x)
                    out[i] = a if out[i] is None else max(out[i], a)
        return out
    blk = lambda b: (lambda k: k.split(":")[0] == b)
    S = {"combined": agg(lambda k: True), "block_temporal": agg(lambda k: k.split(":")[0] in ("temp", "cusum")),
         "block_cross": agg(blk("cross")), "block_state": agg(blk("state")),
         "block_indicators": agg(lambda k: k.split(":")[0] in ("frozen", "miss")),
         "sub_wq": agg(lambda k: k != "miss" and k.split(":")[-1] in WQ),
         "sub_aux": agg(lambda k: k != "miss" and k.split(":")[-1] in AUX)}
    return S


def quantile(v, q):
    s = sorted(v)
    return s[min(len(s) - 1, int(math.ceil(q * len(s))) - 1)] if s else None


def auroc(pos, neg):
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


def auprc(pos, neg):
    if not pos:
        return None
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg], key=lambda x: -x[0])
    tp, ap = 0, 0.0
    for k, (v, l) in enumerate(allv, 1):
        if l:
            tp += 1; ap += tp / k
    return ap / len(pos)


def thresholds(sc, rows, fprs):
    v = [s for s, d in zip(sc, rows) if s is not None and label(d) == "clean"]
    return {str(f): quantile(v, 1 - f) for f in fprs}


def evaluate(sc, rows, thr, cfg):
    lab = [label(d) for d in rows]
    cov = lambda L: (sum(1 for s, l in zip(sc, lab) if l == L and s is not None), sum(1 for l in lab if l == L))
    pos = [s for s, l in zip(sc, lab) if l == "attack" and s is not None]
    neg = [s for s, l in zip(sc, lab) if l == "clean" and s is not None]
    res = {"coverage_scored_total": {L: cov(L) for L in ("clean", "attack", "fault")},
           "prevalence_attack_of_scored": len(pos) / max(1, len(pos) + len(neg)),
           "auroc_attack_vs_clean": auroc(pos, neg), "auprc_attack_vs_clean": auprc(pos, neg), "at_fpr": {}}
    types = sorted({d["atype"] for d in rows if d["atype"] != "none"})
    for f, t in thr.items():
        if t is None:
            continue
        hit = lambda L: [(s is not None and s > t) for s, l in zip(sc, lab) if l == L]
        h = {L: hit(L) for L in ("clean", "attack", "fault")}
        r = {"threshold": t, "tpr_scored": sum(h["attack"]) / max(1, cov("attack")[0]),
             "tpr_all_positives": sum(h["attack"]) / max(1, cov("attack")[1]),
             "fpr_clean": sum(h["clean"]) / max(1, cov("clean")[0]),
             "fpr_fault": sum(h["fault"]) / max(1, cov("fault")[0]), "by_type": {}, "episodes": {}}
        for ty in types:
            idx = [i for i, d in enumerate(rows) if d["atype"] == ty]
            r["by_type"][ty] = {"n": len(idx), "scored": sum(1 for i in idx if sc[i] is not None),
                                "detected": sum(1 for i in idx if sc[i] is not None and sc[i] > t)}
        for a in sorted({d["aid"] for d in rows if d["aid"] > 0}):
            idx = [i for i, d in enumerate(rows) if d["aid"] == a]
            first = next((i for i in idx if sc[i] is not None and sc[i] > t), None)
            r["episodes"][str(a)] = {"type": rows[idx[0]]["atype"], "rows": len(idx),
                                     "delay_rows": None if first is None else first - idx[0],
                                     "delay_s": None if first is None else rows[first]["t"] - rows[idx[0]]["t"]}
        rng, B = random.Random(cfg["seed"]), cfg["boot_block"]
        blocks = [list(range(i, min(i + B, len(rows)))) for i in range(0, len(rows), B)]
        tp = []
        for _ in range(cfg["boot_n"]):
            sel = [i for b in (rng.choice(blocks) for _ in blocks) for i in b]
            a = [sc[i] is not None and sc[i] > t for i in sel if lab[i] == "attack" and sc[i] is not None]
            if a:
                tp.append(sum(a) / len(a))
        r["tpr_scored_block_bootstrap_95"] = [quantile(tp, 0.025), quantile(tp, 0.975)] if tp else None
        res["at_fpr"][f] = r
    return res


def sweep(rows, model, thr, cfg):
    """SYNTHETIC_SIM: inject into the longest clean, fully-present stretch of the given rows."""
    clean = [label(d) == "clean" and all(d[c] is not None for c in CH) for d in rows]
    best, run, start = (0, 0), 0, 0
    for i, ok in enumerate(clean + [False]):
        if ok:
            if run == 0:
                start = i
            run += 1
        else:
            if run > best[1]:
                best = (start, run)
            run = 0
    h, L = cfg["sweep_hist"], cfg["sweep_len"]
    if best[1] < h + L + 5:
        return {"status": "insufficient_clean_stretch", "label": "SYNTHETIC_SIM"}
    k0 = best[0] + h
    out = {"label": "SYNTHETIC_SIM", "threshold_fpr": "0.01", "window_rows": L, "cells": {}}
    t = thr["combined"]["0.01"]
    for kind in ("step", "ramp", "frozen"):
        for c in CH:
            for m in cfg["sweep_mags"]:
                sl = [dict(d) for d in rows[best[0]:k0 + L]]
                base = score(sl, model)["combined"][h:]
                for j in range(h, len(sl)):
                    x = sl[j][c]
                    if kind == "step":
                        sl[j][c] = x + m * model["P"]["sd"][c]
                    elif kind == "ramp":
                        sl[j][c] = x + m * model["P"]["sd"][c] * (j - h + 1) / L
                    else:
                        sl[j][c] = sl[h - 1][c] if m >= cfg["sweep_mags"][0] else x
                s = score(sl, model)["combined"][h:]
                det = [v is not None and v > t for v in s]
                out["cells"][kind + "|" + c + "|" + str(m)] = {
                    "tpr_injected_window": sum(det) / len(det),
                    "control_rate_uninjected": sum(1 for v in base if v is not None and v > t) / len(base)}
            if kind == "frozen":
                break
    return out


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(fused, splits, outdir, cfg=CFG):
    rows = load(fused)
    with open(splits) as f:
        J = json.load(f)
    sp = J["chronological"]
    if len(rows) != J["n_real_samples"]:
        raise ValueError("real row count differs from splits.json")
    part = {k: rows[sp[k]["row_start"]:sp[k]["row_end_exclusive"]] for k in ("train", "val", "test")}
    model = fit(part["train"], cfg)
    sc = {k: score(v, model) for k, v in part.items()}
    thr = {name: thresholds(sc["val"][name], part["val"], cfg["fprs"]) for name in sc["val"]}
    results = {"tier": "A (assumed); dataset-internal; no field detection limit", "val": {}, "test": {}}
    for name in sc["val"]:
        results["val"][name] = evaluate(sc["val"][name], part["val"], thr[name], cfg)
        results["test"][name] = evaluate(sc["test"][name], part["test"], thr[name], cfg)
    results["test_note"] = "Evaluated once with thresholds locked from val clean rows; test contains only the attack types present in it."
    results["thresholds_locked_from_val"] = thr
    results["sweep_val"] = sweep(part["val"], model, thr, cfg)
    os.makedirs(outdir, exist_ok=True)
    cfgj = json.dumps(cfg, sort_keys=True)
    manifest = {"inputs_sha256": {os.path.basename(p): sha(p) for p in (fused, splits)},
                "config_sha256": hashlib.sha256(cfgj.encode()).hexdigest(), "config": cfg,
                "script_sha256": sha(__file__), "ran": "run()", "not_done": ["timegan appendix", "per-sim-state calibration"]}
    for name, obj in (("results.json", results), ("manifest.json", manifest)):
        with open(os.path.join(outdir, name), "w") as f:
            json.dump(obj, f, indent=1)
    return results, manifest


class Tests(unittest.TestCase):
    def synth(self, n=3000, seed=1, attack=None):
        r = random.Random(seed)
        rows, lat = [], 0.0
        for i in range(n):
            lat = 0.98 * lat + r.gauss(0, 0.05)
            d = {c: 1.0 + (j + 1) * 0.1 * lat + r.gauss(0, 0.02) for j, c in enumerate(CH)}
            d.update({v: 1.0 for v in STATE.values()})
            d.update({"t": 1000.0 + i + (500 if i >= n // 2 else 0), "atype": "none", "ftype": "none", "aid": 0})
            rows.append(d)
        return rows

    def test_segments_split_at_gap(self):
        rows = [{"t": float(t)} for t in (0, 1, 2, 3, 100, 101)]
        self.assertEqual(segments(rows, 60), [0, 0, 0, 0, 1, 1])

    def test_missing_is_unavailable_not_zero(self):
        rows = self.synth(400)
        m = fit(rows, CFG)
        rows[300]["TURB_J3"] = None
        T = raw_terms(rows, m["ridge"], CFG)
        self.assertIsNone(T["temp:TURB_J3"][300])
        self.assertIsNone(T["cross:TURB_J3"][300])
        self.assertEqual(T["miss"][300], 1)

    def test_frozen_run_counted(self):
        rows = self.synth(100)
        for i in range(40, 50):
            rows[i]["humidity"] = 7.0
        T = raw_terms(rows, {}, CFG)
        self.assertEqual(T["frozen:humidity"][49], 9)

    def test_step_detected_only_when_large(self):
        rows = self.synth(3000)
        m = fit(rows[:1500], CFG)
        t = thresholds(score(rows[1500:2200], m)["combined"], rows[1500:2200], [0.01])["0.01"]
        big = [dict(d) for d in rows[2200:2500]]
        for d in big[60:]:
            d["Cl_J3"] += 20 * m["P"]["sd"]["Cl_J3"]
        s = score(big, m)["combined"][60:]
        self.assertGreater(sum(1 for v in s if v is not None and v > t) / len(s), 0.9)
        s0 = score(rows[2200:2500], m)["combined"][60:]
        self.assertLess(sum(1 for v in s0 if v is not None and v > t) / len(s0), 0.2)

    def test_auroc_known(self):
        self.assertEqual(auroc([3, 4], [1, 2]), 1.0)
        self.assertEqual(auroc([1, 1], [1, 1]), 0.5)

    def test_end_to_end_on_synthetic_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        rows = self.synth(3000, seed=3)
        cols = ["timestamp", "origin", "attack_id", "attack_type", "fault_type"] + list(CH) + list(STATE.values())
        for i in range(2100, 2160):
            rows[i]["atype"], rows[i]["aid"] = "replay", 1
            rows[i]["Cl_J3"] += 0.5
        with open(d + "/f.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for x in rows:
                w.writerow([datetime.fromtimestamp(x["t"]).isoformat(sep=" "), "real", x["aid"], x["atype"], x["ftype"]] +
                           [x[c] for c in CH] + [x[v] for v in STATE.values()])
        spl = {"n_real_samples": 3000, "chronological": {"train": {"row_start": 0, "row_end_exclusive": 1500},
               "val": {"row_start": 1500, "row_end_exclusive": 2000}, "test": {"row_start": 2000, "row_end_exclusive": 3000}}}
        with open(d + "/s.json", "w") as f:
            json.dump(spl, f)
        cfg = dict(CFG, boot_n=20, sweep_mags=[1, 8])
        res, man = run(d + "/f.csv", d + "/s.json", d + "/out", cfg)
        self.assertEqual(res["test"]["combined"]["coverage_scored_total"]["attack"][1], 60)
        self.assertEqual(set(man["inputs_sha256"]), {"f.csv", "s.json"})


if __name__ == "__main__":
    if len(sys.argv) == 4:
        run(sys.argv[1], sys.argv[2], sys.argv[3])
    else:
        unittest.main()
