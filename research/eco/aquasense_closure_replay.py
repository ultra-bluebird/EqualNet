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


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
