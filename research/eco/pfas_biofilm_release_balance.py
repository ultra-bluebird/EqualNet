# SPDX-License-Identifier: MIT OR Apache-2.0
"""PFAS biofilm release: mass-balance closure with censored analytes, and release-trigger screening.

Inputs are supplied hourly series (no values are assumed): flow, temperature, shear, and inlet/outlet
PFAS concentrations with non-detect flags and reporting limits, plus biofilm mass at the start and end.
Non-detects are treated as intervals [0, LOQ], never as zero. Tier A (assumed). Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, unittest

NG_PER_FLUX_UNIT = 1000.0 * 3600.0
REQUIRED = ("hour", "q_m3_s", "temp_c", "tau_pa", "c_in_ng_l", "c_in_nd", "c_in_loq_ng_l", "c_out_ng_l", "c_out_nd", "c_out_loq_ng_l")


def load_series(path):
    out = []
    with open(path, newline="") as f:
        rd = csv.DictReader(f)
        if not set(REQUIRED) <= set(rd.fieldnames or []):
            raise ValueError("missing columns: " + ", ".join(sorted(set(REQUIRED) - set(rd.fieldnames or []))))
        for r in rd:
            out.append({"hour": float(r["hour"]), "q": float(r["q_m3_s"]), "temp": float(r["temp_c"]), "tau": float(r["tau_pa"]),
                        "cin": None if r["c_in_ng_l"] == "" else float(r["c_in_ng_l"]), "cin_nd": r["c_in_nd"] in ("1", "true", "True"),
                        "cin_loq": float(r["c_in_loq_ng_l"]), "cout": None if r["c_out_ng_l"] == "" else float(r["c_out_ng_l"]),
                        "cout_nd": r["c_out_nd"] in ("1", "true", "True"), "cout_loq": float(r["c_out_loq_ng_l"])})
    return out


def _interval(value, nd, loq):
    if nd:
        if loq is None or loq < 0:
            raise ValueError("a non-detect needs a reporting limit")
        return 0.0, loq
    if value is None or value < 0:
        raise ValueError("a detected value must be non-negative")
    return value, value


def validate(rows):
    if len(rows) < 2:
        raise ValueError("need at least two rows")
    for a, b in zip(rows, rows[1:]):
        if b["hour"] <= a["hour"]:
            raise ValueError("hours must increase")
    for r in rows:
        if r["q"] < 0:
            raise ValueError("negative flow")


def balance(rows, mass_start_ng, mass_end_ng, u_mass_ng, u_q_rel, u_c_rel, k=2.0):
    """Residual = (M_end - M_start) - sum(inflow flux - outflow flux) over the window, with censoring bounds."""
    validate(rows)
    if min(u_mass_ng, u_q_rel, u_c_rel) < 0:
        raise ValueError("uncertainties must be non-negative")
    net_lo = net_hi = net_mid = flux_unc2 = nd_flux_hi = tot_flux_hi = 0.0
    for i, r in enumerate(rows):
        dt = (rows[i + 1]["hour"] - r["hour"]) if i + 1 < len(rows) else (r["hour"] - rows[i - 1]["hour"])
        w = r["q"] * dt * NG_PER_FLUX_UNIT
        ilo, ihi = _interval(r["cin"], r["cin_nd"], r["cin_loq"])
        olo, ohi = _interval(r["cout"], r["cout_nd"], r["cout_loq"])
        net_lo += w * (ilo - ohi)
        net_hi += w * (ihi - olo)
        net_mid += w * ((ilo + ihi) / 2 - (olo + ohi) / 2)
        for lo, hi, nd in ((ilo, ihi, r["cin_nd"]), (olo, ohi, r["cout_nd"])):
            tot_flux_hi += w * hi
            nd_flux_hi += w * hi if nd else 0.0
            if not nd:
                flux_unc2 += (u_c_rel * w * hi) ** 2
    d_mass = mass_end_ng - mass_start_ng
    u_total = math.sqrt(u_mass_ng ** 2 + (u_q_rel * abs(net_mid)) ** 2 + flux_unc2)
    res_lo, res_hi = d_mass - net_hi, d_mass - net_lo
    closed = (res_lo - k * u_total) <= 0.0 <= (res_hi + k * u_total)
    return {"delta_biofilm_mass_ng": d_mass, "net_in_minus_out_ng_low": net_lo, "net_in_minus_out_ng_mid": net_mid, "net_in_minus_out_ng_high": net_hi,
            "residual_ng_low": res_lo, "residual_ng_high": res_hi, "u_total_ng": u_total, "k": k,
            "closed_within_uncertainty": closed, "censoring_interval_wider_than_measurement_uncertainty": (res_hi - res_lo) > 2 * k * u_total,
            "fraction_of_flux_upper_bound_from_non_detects": nd_flux_hi / tot_flux_hi if tot_flux_hi > 0 else None,
            "mass_leaves_boundary": d_mass < 0 and net_hi < 0, "tier": "A (assumed); declared uncertainties"}


def _release_series(rows, which):
    out = []
    for i, r in enumerate(rows):
        dt = (rows[i + 1]["hour"] - r["hour"]) if i + 1 < len(rows) else (r["hour"] - rows[i - 1]["hour"])
        w = r["q"] * dt * NG_PER_FLUX_UNIT
        ilo, ihi = _interval(r["cin"], r["cin_nd"], r["cin_loq"])
        olo, ohi = _interval(r["cout"], r["cout_nd"], r["cout_loq"])
        c_out = {"low": olo, "mid": (olo + ohi) / 2, "high": ohi}[which]
        c_in = {"low": ihi, "mid": (ilo + ihi) / 2, "high": ilo}[which]
        out.append(w * (c_out - c_in))
    return out


def _q(v, p):
    s = sorted(v)
    return s[min(len(s) - 1, max(0, int(math.ceil(p * len(s))) - 1))]


def trigger_table(rows, pulse_quantile=0.9, block=12, n_perm=2000, seed=42):
    validate(rows)
    rng = random.Random(seed)
    cov = {"flow": [r["q"] for r in rows], "temperature": [r["temp"] for r in rows], "shear": [r["tau"] for r in rows]}
    series = {w: _release_series(rows, w) for w in ("low", "mid", "high")}
    n = len(rows)
    out = []

    def effect(flags, which, subset=None):
        idx = range(n) if subset is None else subset
        a = [series[which][i] for i in idx if flags[i]]
        b = [series[which][i] for i in idx if not flags[i]]
        return (sum(a) / len(a) - sum(b) / len(b)) if a and b else None

    for name, v in cov.items():
        thr = _q(v, pulse_quantile)
        flags = [x > thr for x in v]
        obs = effect(flags, "mid")
        if obs is None:
            out.append({"covariate": name, "status": "no_pulse_or_no_baseline"})
            continue
        ge = 0
        blocks = [flags[i:i + block] for i in range(0, n, block)]
        for _ in range(n_perm):
            order = list(range(len(blocks)))
            rng.shuffle(order)
            perm = [x for j in order for x in blocks[j]]
            e = effect(perm, "mid")
            ge += e is not None and abs(e) >= abs(obs)
        out.append({"covariate": name, "pulse_threshold": thr, "pulse_hours": sum(flags), "mean_net_export_ng_per_h_pulse_minus_other": obs,
                    "effect_low_bound": effect(flags, "low"), "effect_high_bound": effect(flags, "high"),
                    "block_permutation_p": (ge + 1) / (n_perm + 1), "block_hours": block, "permutations": n_perm,
                    "interpretation": "association only; covariates are correlated, see conditional rows"})
    qflags = [x > _q(cov["flow"], pulse_quantile) for x in cov["flow"]]
    low_flow = [i for i in range(n) if not qflags[i]]
    thr = _q(cov["shear"], pulse_quantile)
    sflags = [x > thr for x in cov["shear"]]
    e = effect(sflags, "mid", low_flow)
    out.append({"covariate": "shear_given_flow_not_in_pulse", "pulse_threshold": thr, "pulse_hours": sum(1 for i in low_flow if sflags[i]),
                "mean_net_export_ng_per_h_pulse_minus_other": e,
                "status": "ok" if e is not None else "shear_pulses_coincide_with_flow_pulses_not_separable",
                "interpretation": "restricted to hours with flow below its pulse threshold"})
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


def run(series_csv, mass_start, mass_end, u_mass, u_q_rel, u_c_rel, outdir):
    rows = load_series(series_csv)
    os.makedirs(outdir, exist_ok=True)
    res = balance(rows, mass_start, mass_end, u_mass, u_q_rel, u_c_rel)
    write_csv(os.path.join(outdir, "pfas_balance_closure.csv"), [res])
    write_csv(os.path.join(outdir, "pfas_release_triggers.csv"), trigger_table(rows))
    h = hashlib.sha256()
    with open(series_csv, "rb") as f:
        h.update(f.read())
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump({"input_sha256": h.hexdigest(), "balance": res, "tier": "A (assumed)"}, f, indent=1)
    return res


def synth(seed=1, hours=600, loq=1.0, cin_level=20.0, release_frac=0.05, uptake_frac=0.02, tau_trigger=2.0, drop_release_share=0.0, noise=0.03):
    rng = random.Random(seed)
    m0 = 1e11
    m, rows = m0, []
    storm = 0.0
    for t in range(hours):
        if rng.random() < 0.02:
            storm = 3.0
        storm *= 0.8
        q = 2.0 + 0.8 * math.sin(2 * math.pi * t / 24) + storm + rng.gauss(0, 0.05)
        tau = 0.25 * q * q
        temp = 22 + 6 * math.sin(2 * math.pi * t / (24 * 30)) + rng.gauss(0, 0.5)
        cin = cin_level * math.exp(rng.gauss(0, 0.05))
        w = q * NG_PER_FLUX_UNIT
        uptake = uptake_frac * w * cin
        release = release_frac * m if tau > tau_trigger else 0.0
        m += uptake - release
        cout = cin + ((release * (1 - drop_release_share)) - uptake) / w
        rows.append({"hour": float(t), "q": q, "temp": temp, "tau": tau,
                     "cin": cin if cin >= loq else None, "cin_nd": cin < loq, "cin_loq": loq,
                     "cout": max(cout, 0.0) * math.exp(rng.gauss(0, noise)) if cout >= loq else None, "cout_nd": cout < loq, "cout_loq": loq})
    return rows, m0, m


class Tests(unittest.TestCase):
    def test_closed_balance_and_release_triggered_by_shear_not_temperature(self):
        rows, m0, m1 = synth(1)
        res = balance(rows, m0, m1, u_mass_ng=0.002 * m0, u_q_rel=0.02, u_c_rel=0.03)
        self.assertTrue(res["closed_within_uncertainty"])
        tab = {r["covariate"]: r for r in trigger_table(rows, n_perm=400)}
        self.assertLess(tab["shear"]["block_permutation_p"], 0.05)
        self.assertGreater(tab["shear"]["mean_net_export_ng_per_h_pulse_minus_other"], 0.0)
        self.assertGreater(tab["temperature"]["block_permutation_p"], 0.05)

    def test_unaccounted_release_breaks_closure(self):
        rows, m0, m1 = synth(2, drop_release_share=0.5)
        res = balance(rows, m0, m1, u_mass_ng=0.002 * m0, u_q_rel=0.02, u_c_rel=0.03)
        self.assertFalse(res["closed_within_uncertainty"])

    def test_non_detects_widen_the_residual_interval_and_are_not_zero(self):
        rows, m0, m1 = synth(3, cin_level=0.7, loq=1.0, release_frac=0.0)
        res = balance(rows, m0, m1, u_mass_ng=0.002 * m0, u_q_rel=0.02, u_c_rel=0.03)
        self.assertGreater(res["fraction_of_flux_upper_bound_from_non_detects"], 0.9)
        self.assertGreater(res["residual_ng_high"] - res["residual_ng_low"], 0.0)
        zeroed = [dict(r, cin=0.0, cin_nd=False, cout=0.0 if r["cout_nd"] else r["cout"], cout_nd=False) for r in rows]
        z = balance(zeroed, m0, m1, 0.002 * m0, 0.02, 0.03)
        self.assertEqual(z["residual_ng_high"], z["residual_ng_low"])

    def test_input_validation(self):
        rows, m0, m1 = synth(4, hours=10)
        with self.assertRaises(ValueError):
            balance(rows[:1], m0, m1, 1, 0.1, 0.1)
        bad = [dict(r) for r in rows]
        bad[3]["hour"] = bad[2]["hour"]
        with self.assertRaises(ValueError):
            balance(bad, m0, m1, 1, 0.1, 0.1)
        nd = [dict(r) for r in rows]
        nd[0]["cin_nd"], nd[0]["cin_loq"] = True, None
        with self.assertRaises(ValueError):
            balance(nd, m0, m1, 1, 0.1, 0.1)

    def test_end_to_end_csv(self):
        import tempfile
        d = tempfile.mkdtemp()
        rows, m0, m1 = synth(5, hours=300)
        with open(d + "/s.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(REQUIRED)
            for r in rows:
                w.writerow([r["hour"], r["q"], r["temp"], r["tau"], "" if r["cin"] is None else r["cin"], int(r["cin_nd"]), r["cin_loq"],
                            "" if r["cout"] is None else r["cout"], int(r["cout_nd"]), r["cout_loq"]])
        res = run(d + "/s.csv", m0, m1, 0.002 * m0, 0.02, 0.03, d + "/out")
        self.assertTrue(os.path.exists(d + "/out/pfas_release_triggers.csv"))
        self.assertIn("closed_within_uncertainty", res)


if __name__ == "__main__":
    if len(sys.argv) == 8:
        run(sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6]), sys.argv[7])
    else:
        unittest.main()
