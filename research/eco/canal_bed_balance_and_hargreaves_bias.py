# SPDX-License-Identifier: MIT OR Apache-2.0
"""Canal-bed water balance closure and Hargreaves-versus-Penman-Monteith bias.

Both parts read daily CSV files that the caller supplies (for example daily records exported from a
weather network). No site constants or uncertainties are assumed: uncertainties must be declared.
Builds on fao56_reference_et.py (same folder). Tier A (assumed): arithmetic on supplied data only.
Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, unittest
from datetime import date
import fao56_reference_et as F

MM_PER_INCH = 25.4
CHI2_2DOF_95 = 5.991


def inches_to_mm(x):
    return x * MM_PER_INCH


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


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


def _num(s):
    if s is None or s == "":
        return None
    v = float(s)
    return v if math.isfinite(v) else None


def load_balance_days(path):
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out.append({"date": r["date"], "precip_mm": _num(r["precip_mm"]), "precip_flag": r.get("precip_flag", "ok") or "ok",
                        "et_mm": _num(r["et_mm"]), "applied_mm": _num(r["applied_mm"]), "storage_change_mm": _num(r["storage_change_mm"])})
    return out


UNC_KEYS = ("storage_abs_mm", "applied_rel", "et_rel", "precip_rel")


def balance_fit(days, unc):
    """dS = P(1-r) + A - ET - perc. Least squares in (r, perc); all depths in mm per day."""
    if not isinstance(unc, dict) or set(unc) != set(UNC_KEYS) or any(not (isinstance(unc[k], (int, float)) and unc[k] > 0) for k in UNC_KEYS):
        raise ValueError("declare positive uncertainties for: " + ", ".join(UNC_KEYS))
    used, excluded = [], {"missing_value": 0, "precip_flag_not_ok": 0}
    for d in days:
        vals = (d["precip_mm"], d["et_mm"], d["applied_mm"], d["storage_change_mm"])
        if any(v is None for v in vals) or min(d["precip_mm"], d["et_mm"], d["applied_mm"]) < 0:
            excluded["missing_value"] += 1
        elif d["precip_flag"] != "ok":
            excluded["precip_flag_not_ok"] += 1
        else:
            used.append(d)
    if len(used) < 5:
        return {"status": "insufficient_days", "days_used": len(used), "excluded": excluded}
    sw = swp = swpp = swc = swcp = 0.0
    rows = []
    for d in used:
        P, A, E, dS = d["precip_mm"], d["applied_mm"], d["et_mm"], d["storage_change_mm"]
        u2 = unc["storage_abs_mm"] ** 2 + (unc["applied_rel"] * A) ** 2 + (unc["et_rel"] * E) ** 2 + (unc["precip_rel"] * P) ** 2
        c, w = dS - P - A + E, 1.0 / u2
        sw += w; swp += w * P; swpp += w * P * P; swc += w * c; swcp += w * c * P
        rows.append((d["date"], P, c, u2))
    det = sw * swpp - swp * swp
    rain_days = sum(1 for d in used if d["precip_mm"] > 0)
    res = {"status": "ok", "label": "tier A, declared uncertainties only", "days_used": len(used), "rain_days": rain_days, "excluded": excluded}
    if rain_days >= 3 and det > 1e-9 * max(sw * swpp, 1e-12):
        r = -(sw * swcp - swp * swc) / det
        perc = -(swpp * swc - swp * swcp) / det
        cov = {"rr": sw / det, "pp": swpp / det, "rp": -swp / det}
        res["r_identifiable"] = True
    else:
        perc, r, cov = -swc / sw, None, {"pp": 1.0 / sw}
        res["r_identifiable"] = False
    res["percolation_mm_per_day"] = perc
    res["runoff_fraction"] = r
    res["percolation_se"] = math.sqrt(cov["pp"])
    if r is not None:
        res["runoff_fraction_se"] = math.sqrt(cov["rr"])
        res["joint_95_half_width_runoff_fraction"] = math.sqrt(CHI2_2DOF_95 * cov["rr"])
        res["joint_95_half_width_percolation_mm"] = math.sqrt(CHI2_2DOF_95 * cov["pp"])
        res["estimate_inside_physical_box"] = 0.0 <= r <= 1.0 and perc >= 0.0
    zs = [(c + (r or 0.0) * P + perc) / math.sqrt(u2) for _, P, c, u2 in rows]
    dof = max(1, len(zs) - (2 if r is not None else 1))
    res["residual_mean_mm"] = sum(math.sqrt(u2) * z for z, (_, _, _, u2) in zip(zs, rows)) / len(zs)
    res["reduced_chi_square"] = sum(z * z for z in zs) / dof
    res["fraction_within_2_sigma"] = sum(1 for z in zs if abs(z) <= 2.0) / len(zs)
    res["closure_within_declared_uncertainty"] = abs(res["reduced_chi_square"] - 1.0) < 3.0 * math.sqrt(2.0 / dof)
    return res


def season(month):
    return {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM", 6: "JJA", 7: "JJA", 8: "JJA", 9: "SON", 10: "SON", 11: "SON"}[month]


def load_bias_days(path):
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out.append({"date": r["date"], "tmax_c": _num(r["tmax_c"]), "tmin_c": _num(r["tmin_c"]), "et_pm_mm": _num(r["et_pm_mm"]),
                        "rh_mean": _num(r.get("rh_mean")), "wind_2m": _num(r.get("wind_2m"))})
    return out


def paired_days(days, lat_deg):
    out = []
    for d in days:
        if d["tmax_c"] is None or d["tmin_c"] is None or d["et_pm_mm"] is None or d["tmax_c"] < d["tmin_c"] or d["et_pm_mm"] <= 0:
            continue
        y, m, dd = (int(x) for x in d["date"].split("-"))
        doy = date(y, m, dd).timetuple().tm_yday
        hs = F.hargreaves(d["tmax_c"], d["tmin_c"], F.ra_daily(lat_deg, doy))
        out.append({"month": m, "season": season(m), "hs": hs, "pm": d["et_pm_mm"], "rh": d["rh_mean"], "wind": d["wind_2m"],
                    "hs_no_conversion": F.hargreaves(d["tmax_c"], d["tmin_c"], F.ra_daily(lat_deg, doy), convert=False)})
    return out


def _quant(v, q):
    s = sorted(v)
    return s[min(len(s) - 1, max(0, int(math.ceil(q * len(s))) - 1))]


def block_bootstrap(rows, stat, block, n_boot, seed):
    rng = random.Random(seed)
    blocks = [rows[i:i + block] for i in range(0, len(rows), block)]
    vals = []
    for _ in range(n_boot):
        s = [x for b in (rng.choice(blocks) for _ in blocks) for x in b]
        vals.append(stat(s))
    return _quant(vals, 0.025), _quant(vals, 0.975)


def bias_table(pairs, block=7, n_boot=500, seed=42):
    def mean_bias(r): return sum(x["hs"] - x["pm"] for x in r) / len(r)
    def ratio(r): return sum(x["hs"] for x in r) / sum(x["pm"] for x in r)
    groups = {"all": pairs}
    for p in pairs:
        groups.setdefault("season_" + p["season"], []).append(p)
        groups.setdefault("month_%02d" % p["month"], []).append(p)
    for key in ("rh", "wind"):
        vals = sorted(p[key] for p in pairs if p[key] is not None)
        if len(vals) >= 30:
            lo, hi = _quant(vals, 1 / 3), _quant(vals, 2 / 3)
            for p in pairs:
                if p[key] is not None:
                    groups.setdefault("%s_%s" % (key, "low" if p[key] <= lo else ("mid" if p[key] <= hi else "high")), []).append(p)
    rows = []
    for name, g in sorted(groups.items()):
        if len(g) < 10:
            rows.append({"group": name, "n_days": len(g), "status": "too_few_days"})
            continue
        b_lo, b_hi = block_bootstrap(g, mean_bias, block, n_boot, seed)
        r_lo, r_hi = block_bootstrap(g, ratio, block, n_boot, seed)
        rows.append({"group": name, "n_days": len(g), "mean_pm_mm_day": sum(x["pm"] for x in g) / len(g),
                     "mean_bias_mm_day_hs_minus_pm": mean_bias(g), "bias_ci95_low": b_lo, "bias_ci95_high": b_hi,
                     "ratio_hs_over_pm": ratio(g), "ratio_ci95_low": r_lo, "ratio_ci95_high": r_hi,
                     "ratio_without_0p408_conversion": sum(x["hs_no_conversion"] for x in g) / sum(x["pm"] for x in g),
                     "bootstrap": "moving blocks of %d days, %d resamples" % (block, n_boot)})
    return rows


def run(balance_csv, bias_csv, lat_deg, unc, outdir):
    os.makedirs(outdir, exist_ok=True)
    manifest = {"script_sha256": sha_file(__file__), "tier": "A (assumed); arithmetic on supplied data"}
    if balance_csv:
        res = balance_fit(load_balance_days(balance_csv), unc)
        write_csv(os.path.join(outdir, "bed_balance_fit.csv"), [{k: v for k, v in res.items() if not isinstance(v, dict)}])
        manifest["balance_fit"] = res
        manifest["balance_input_sha256"] = sha_file(balance_csv)
    if bias_csv:
        tab = bias_table(paired_days(load_bias_days(bias_csv), lat_deg))
        write_csv(os.path.join(outdir, "hargreaves_bias_table.csv"), tab)
        manifest["bias_input_sha256"] = sha_file(bias_csv)
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


def _synth_balance(n=300, seed=1, r=0.2, perc=2.0, sd=0.3, flag_every=0):
    rng = random.Random(seed)
    days = []
    for i in range(n):
        P = rng.uniform(1, 20) if rng.random() < 0.2 else 0.0
        A, E = rng.uniform(4, 6), rng.uniform(5, 7)
        dS = P * (1 - r) + A - E - perc + rng.gauss(0, sd)
        flag = "suspect" if flag_every and i % flag_every == 0 else "ok"
        days.append({"date": "2026-01-01", "precip_mm": P, "precip_flag": flag, "et_mm": E, "applied_mm": A, "storage_change_mm": dS})
    return days


UNC = {"storage_abs_mm": 0.3, "applied_rel": 0.02, "et_rel": 0.02, "precip_rel": 0.05}


class Tests(unittest.TestCase):
    def test_balance_recovers_runoff_and_percolation(self):
        res = balance_fit(_synth_balance(), UNC)
        self.assertTrue(res["r_identifiable"])
        self.assertAlmostEqual(res["runoff_fraction"], 0.2, delta=3 * res["runoff_fraction_se"] + 0.02)
        self.assertAlmostEqual(res["percolation_mm_per_day"], 2.0, delta=3 * res["percolation_se"] + 0.05)
        self.assertTrue(res["closure_within_declared_uncertainty"])
        self.assertTrue(res["estimate_inside_physical_box"])

    def test_no_rain_makes_runoff_unidentifiable_and_flagged_precip_is_excluded(self):
        dry = [dict(d, precip_mm=0.0) for d in _synth_balance(120, seed=2)]
        res = balance_fit(dry, UNC)
        self.assertFalse(res["r_identifiable"])
        self.assertIsNone(res["runoff_fraction"])
        flagged = balance_fit(_synth_balance(200, seed=3, flag_every=5), UNC)
        self.assertEqual(flagged["excluded"]["precip_flag_not_ok"], 40)
        self.assertEqual(flagged["days_used"], 160)

    def test_missing_uncertainty_declaration_is_rejected(self):
        with self.assertRaises(ValueError):
            balance_fit(_synth_balance(20), {"storage_abs_mm": 0.3})

    def test_wrong_closure_is_detected(self):
        bad = _synth_balance()
        for d in bad:
            d["storage_change_mm"] += 1.5
        res = balance_fit(bad, UNC)
        self.assertGreater(res["percolation_mm_per_day"], 0.0)
        broken = _synth_balance(seed=4)
        for i, d in enumerate(broken):
            d["storage_change_mm"] += 3.0 * math.sin(i / 3.0)
        self.assertFalse(balance_fit(broken, UNC)["closure_within_declared_uncertainty"])

    def test_bias_table_recovers_planted_ratio_and_conversion_error(self):
        rng = random.Random(5)
        rows = []
        for i in range(730):
            doy = i % 365 + 1
            m = date.fromordinal(date(2025, 1, 1).toordinal() + doy - 1).month
            tmax = 25 + 14 * math.sin(2 * math.pi * (doy - 110) / 365) + rng.gauss(0, 1)
            tmin = tmax - 14 - rng.gauss(0, 1)
            ra = F.ra_daily(33.5, doy)
            hs = F.hargreaves(tmax, tmin, ra)
            rows.append({"date": "2025-%02d-%02d" % (m, 1 + i % 28), "tmax_c": tmax, "tmin_c": tmin, "et_pm_mm": hs / 1.10 * (1 + rng.gauss(0, 0.03)),
                         "rh_mean": rng.uniform(10, 60), "wind_2m": rng.uniform(1, 4)})
        tab = {r["group"]: r for r in bias_table(paired_days(rows, 33.5), n_boot=200)}
        self.assertAlmostEqual(tab["all"]["ratio_hs_over_pm"], 1.10, delta=0.03)
        self.assertLess(tab["all"]["ratio_ci95_low"], 1.10)
        self.assertGreater(tab["all"]["ratio_ci95_high"], 1.10)
        self.assertAlmostEqual(tab["all"]["ratio_without_0p408_conversion"] / tab["all"]["ratio_hs_over_pm"], 1 / 0.408, places=6)
        self.assertIn("season_JJA", tab)
        self.assertIn("rh_low", tab)

    def test_end_to_end_files(self):
        import tempfile
        d = tempfile.mkdtemp()
        days = _synth_balance(60, seed=6)
        with open(d + "/b.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "precip_mm", "precip_flag", "et_mm", "applied_mm", "storage_change_mm"])
            for x in days:
                w.writerow([x["date"], x["precip_mm"], x["precip_flag"], x["et_mm"], x["applied_mm"], x["storage_change_mm"]])
        with open(d + "/h.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "tmax_c", "tmin_c", "et_pm_mm"])
            for i in range(60):
                w.writerow(["2026-06-%02d" % (1 + i % 28), 40 + i % 3, 25, 7.0 + 0.01 * i])
        man = run(d + "/b.csv", d + "/h.csv", 33.5, UNC, d + "/out")
        self.assertTrue(os.path.exists(d + "/out/bed_balance_fit.csv") and os.path.exists(d + "/out/hargreaves_bias_table.csv"))
        self.assertIn("balance_fit", man)


if __name__ == "__main__":
    if len(sys.argv) == 5:
        run(sys.argv[1] or None, sys.argv[2] or None, float(sys.argv[3]), UNC, sys.argv[4])
    else:
        unittest.main()
