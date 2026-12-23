# SPDX-License-Identifier: MIT OR Apache-2.0
"""Dry versus evaporative heat rejection: paired annual PUE and on-site WUE from hourly dry-bulb and humidity.

A transparent parametric model (Carnot-fraction chiller, free cooling below a reject-temperature limit,
fan overheads, tower makeup water). Parameters are declared illustrative values, not facility measurements.
Real hourly weather must be supplied for any site claim; the built-in climate is a TOY year with a
Phoenix-like seasonal shape, labelled SYNTHETIC_SIM. Tier A (assumed). Standard library only.
"""
import csv, json, math, os, sys, hashlib, random, datetime, itertools, unittest

P_DEFAULT = dict(it_kw=1000.0, other_frac=0.08, t_chw_supply=20.0, t_chw_return=28.0, evap_approach=3.0, hx_approach=4.0, eta=0.5,
                 tower_approach=4.0, dry_approach=10.0, cond_approach=4.0, fan_wet=0.03, fan_dry=0.06, cycles=4.0, hfg_mj_per_kg=2.43, cop_max=12.0,
                 pressure_kpa=101.0)


def e0(t):
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def wet_bulb(t_c, rh_pct, p_kpa=101.325):
    if not (0.0 < rh_pct <= 100.0):
        raise ValueError("rh_pct must be in (0, 100]")
    ea, g = rh_pct / 100.0 * e0(t_c), 0.000662 * p_kpa
    lo, hi = t_c - 60.0, t_c
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if e0(mid) - g * (t_c - mid) > ea:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2.0


def check_params(p):
    for k in ("it_kw", "eta", "cycles", "hfg_mj_per_kg", "cop_max"):
        if p[k] <= 0:
            raise ValueError(k + " must be positive")
    if p["cycles"] <= 1.0 or not 0 < p["eta"] <= 1.0:
        raise ValueError("cycles must exceed 1 and eta lie in (0, 1]")
    if p["t_chw_supply"] - p["evap_approach"] <= -50:
        raise ValueError("unphysical evaporator temperature")


def hour(db, wb, p, option):
    t_rej = wb + p["tower_approach"] if option == "evaporative" else db + p["dry_approach"]
    free = t_rej <= p["t_chw_return"] - p["hx_approach"]
    if free:
        comp, q_rej = 0.0, p["it_kw"]
    else:
        t_evap = p["t_chw_supply"] - p["evap_approach"]
        lift = t_rej + p["cond_approach"] - t_evap
        cop = min(p["cop_max"], p["eta"] * (t_evap + 273.15) / lift)
        comp = p["it_kw"] / cop
        q_rej = p["it_kw"] + comp
    fans = (p["fan_wet"] if option == "evaporative" else p["fan_dry"]) * q_rej
    total = p["it_kw"] + comp + fans + p["other_frac"] * p["it_kw"]
    water_l = q_rej / (p["hfg_mj_per_kg"] * 1000.0) * 3600.0 * p["cycles"] / (p["cycles"] - 1.0) if option == "evaporative" else 0.0
    return total, water_l, free


def annual(rows, p=None):
    """rows: list of dicts with month, db, wb. Returns paired metrics for the whole set and by month."""
    p = dict(P_DEFAULT, **(p or {}))
    check_params(p)
    out = {}
    for opt in ("evaporative", "dry"):
        e = w = 0.0
        free = 0
        bym = {}
        for r in rows:
            t, wl, f = hour(r["db"], r["wb"], p, opt)
            e += t; w += wl; free += f
            m = bym.setdefault(r["month"], [0.0, 0.0, 0, 0])
            m[0] += t; m[1] += wl; m[2] += f; m[3] += 1
        out[opt] = {"pue": e / (p["it_kw"] * len(rows)), "wue_l_per_kwh_it": w / (p["it_kw"] * len(rows)), "free_cooling_share": free / len(rows),
                    "by_month": {k: {"pue": v[0] / (p["it_kw"] * v[3]), "wue": v[1] / (p["it_kw"] * v[3]), "free_share": v[2] / v[3]} for k, v in bym.items()}}
    d_pue = out["dry"]["pue"] - out["evaporative"]["pue"]
    saved = out["evaporative"]["wue_l_per_kwh_it"] - out["dry"]["wue_l_per_kwh_it"]
    out["extra_energy_kwh_per_kwh_it"] = d_pue
    out["relative_pue_penalty"] = d_pue / out["evaporative"]["pue"]
    out["onsite_water_saved_l_per_kwh_it"] = saved
    out["onsite_water_saved_share"] = saved / out["evaporative"]["wue_l_per_kwh_it"] if out["evaporative"]["wue_l_per_kwh_it"] > 0 else None
    out["breakeven_grid_water_intensity_l_per_kwh"] = saved / d_pue if d_pue > 0 else None
    out["note_breakeven"] = "if the grid's water use per kWh exceeds this value, the extra electricity uses more water than the dry option saves on site"
    return out


def sensitivity(rows, base=None):
    base = dict(P_DEFAULT, **(base or {}))
    grid = {"eta": (0.4, 0.5, 0.6), "dry_approach": (8.0, 10.0, 15.0), "tower_approach": (3.0, 4.0, 6.0)}
    res = []
    for vals in itertools.product(*grid.values()):
        a = annual(rows, dict(base, **dict(zip(grid, vals))))
        res.append((dict(zip(grid, vals)), a))
    keys = ("relative_pue_penalty", "onsite_water_saved_l_per_kwh_it", "breakeven_grid_water_intensity_l_per_kwh")
    return {k: (min(a[k] for _, a in res if a[k] is not None), max(a[k] for _, a in res if a[k] is not None)) for k in keys}


def toy_climate_year(seed=1):
    tmax = [20, 22, 26, 31, 36, 41, 41, 40, 38, 32, 25, 19]
    tmin = [6, 8, 11, 15, 20, 25, 28, 28, 24, 17, 10, 6]
    dew = [0, 0, 1, 1, 2, 4, 13, 14, 9, 4, 1, 0]
    rng = random.Random(seed)
    rows = []
    day0 = datetime.date(2025, 1, 1)
    for d in range(365):
        dt = day0 + datetime.timedelta(days=d)
        m = dt.month - 1
        shift = rng.gauss(0, 2.0)
        td = dew[m] + rng.gauss(0, 2.0)
        for h in range(24):
            db = (tmax[m] + tmin[m]) / 2 + shift + (tmax[m] - tmin[m]) / 2 * math.sin(2 * math.pi * (h - 9) / 24)
            rh = max(3.0, min(100.0, 100.0 * e0(min(td, db - 1.0)) / e0(db)))
            rows.append({"month": dt.month, "db": db, "rh": rh, "wb": wet_bulb(db, rh)})
    return rows


def load_hourly(path):
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            t = datetime.datetime.fromisoformat(r["timestamp"])
            db, rh = float(r["temp_c"]), float(r["rh_pct"])
            p = float(r["pressure_kpa"]) if r.get("pressure_kpa") else 101.325
            out.append({"month": t.month, "db": db, "rh": rh, "wb": wet_bulb(db, rh, p)})
    return out


def pct(v, q):
    s = sorted(v)
    return s[min(len(s) - 1, int(math.ceil(q * len(s))) - 1)]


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


def run(outdir, hourly_csv=None, params=None):
    os.makedirs(outdir, exist_ok=True)
    rows = load_hourly(hourly_csv) if hourly_csv else toy_climate_year()
    label = "measured hourly weather supplied by caller" if hourly_csv else "SYNTHETIC_SIM toy climate, not station data"
    a = annual(rows, params)
    monthly = [{"month": m, "pue_evaporative": a["evaporative"]["by_month"][m]["pue"], "pue_dry": a["dry"]["by_month"][m]["pue"],
                "wue_evaporative_l_per_kwh_it": a["evaporative"]["by_month"][m]["wue"], "wue_dry": a["dry"]["by_month"][m]["wue"],
                "free_share_evaporative": a["evaporative"]["by_month"][m]["free_share"], "free_share_dry": a["dry"]["by_month"][m]["free_share"],
                "weather_label": label} for m in sorted(a["evaporative"]["by_month"])]
    write_csv(os.path.join(outdir, "paired_pue_wue_monthly.csv"), monthly)
    summer = [r["wb"] for r in rows if r["month"] in (6, 7, 8)]
    summ = {"label": label, "annual": {k: v for k, v in a.items() if not isinstance(v, dict)}, "annual_pue_evaporative": a["evaporative"]["pue"], "annual_pue_dry": a["dry"]["pue"],
            "annual_wue_evaporative": a["evaporative"]["wue_l_per_kwh_it"], "summer_wet_bulb_c": {"p50": pct(summer, 0.5), "p95": pct(summer, 0.95), "p99": pct(summer, 0.99)},
            "sensitivity_ranges": sensitivity(rows, params), "parameters": dict(P_DEFAULT, **(params or {}))}
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    summ["script_sha256"] = h.hexdigest()
    summ["tier"] = "A (assumed); illustrative parameters"
    with open(os.path.join(outdir, "summary.json"), "w") as f:
        json.dump(summ, f, indent=1)
    return summ


class Tests(unittest.TestCase):
    def test_wet_bulb_matches_known_values_and_bounds(self):
        self.assertAlmostEqual(wet_bulb(20.0, 50.0), 13.7, delta=0.25)
        self.assertAlmostEqual(wet_bulb(25.0, 100.0), 25.0, delta=1e-6)
        self.assertLess(wet_bulb(40.0, 15.0), 24.0)
        with self.assertRaises(ValueError):
            wet_bulb(20.0, 0.0)

    def test_dry_option_uses_no_water_and_more_energy_across_the_toy_year(self):
        a = annual(toy_climate_year())
        self.assertEqual(a["dry"]["wue_l_per_kwh_it"], 0.0)
        self.assertGreater(a["evaporative"]["wue_l_per_kwh_it"], 1.0)
        self.assertGreater(a["dry"]["pue"], a["evaporative"]["pue"])
        self.assertGreater(a["onsite_water_saved_l_per_kwh_it"], 0.0)
        self.assertGreater(a["breakeven_grid_water_intensity_l_per_kwh"], 0.0)

    def test_penalty_is_larger_in_summer_than_in_winter(self):
        a = annual(toy_climate_year())
        gap = lambda m: a["dry"]["by_month"][m]["pue"] - a["evaporative"]["by_month"][m]["pue"]
        self.assertGreater(gap(7), gap(1))
        self.assertGreater(a["evaporative"]["by_month"][7]["wue"], a["evaporative"]["by_month"][1]["wue"] - 1e-9)

    def test_free_cooling_is_more_available_when_evaporative(self):
        a = annual(toy_climate_year())
        self.assertGreater(a["evaporative"]["free_cooling_share"], a["dry"]["free_cooling_share"])

    def test_better_chiller_lowers_pue_and_bad_parameters_raise(self):
        rows = toy_climate_year()
        self.assertLess(annual(rows, {"eta": 0.6})["dry"]["pue"], annual(rows, {"eta": 0.4})["dry"]["pue"])
        with self.assertRaises(ValueError):
            annual(rows, {"cycles": 1.0})
        with self.assertRaises(ValueError):
            annual(rows, {"eta": 0.0})

    def test_sensitivity_reports_ordered_ranges(self):
        s = sensitivity(toy_climate_year())
        for lo, hi in s.values():
            self.assertLessEqual(lo, hi)

    def test_loader_and_end_to_end(self):
        import tempfile
        d = tempfile.mkdtemp()
        with open(d + "/w.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["timestamp", "temp_c", "rh_pct"])
            for i in range(240):
                t = datetime.datetime(2025, 7, 1) + datetime.timedelta(hours=i)
                w.writerow([t.isoformat(), 35 + 6 * math.sin(2 * math.pi * (t.hour - 9) / 24), 15 + 5 * math.cos(i / 7)])
        s = run(d + "/out", d + "/w.csv")
        self.assertIn("measured", s["label"])
        self.assertTrue(os.path.exists(d + "/out/paired_pue_wue_monthly.csv"))


if __name__ == "__main__":
    if len(sys.argv) in (2, 3):
        run(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
    else:
        unittest.main()
