# SPDX-License-Identifier: MIT OR Apache-2.0
"""Receiver matching: time-matched useful fraction of delivered heat for candidate heat sinks.

useful = sum(min(qualified delivered power, demand) * dt), where delivered power counts only while the supply
temperature meets the receiver's required temperature plus a heat-exchanger approach. Optional lossy storage
shifts surplus to later deficits. Required temperatures are inputs: values are provided only where a source
was found (digesters, single-effect absorption cooling); biosolids drying and brine concentration must be
declared by the caller. Demand and supply shapes below are SYNTHETIC_SIM. Tier A (assumed).
Standard library only.
"""
import csv, json, math, os, sys, hashlib, random, unittest

SOURCED_REQUIREMENTS = {
    "digester_mesophilic": {"t_required_c": 38.0, "basis": "operating range 35-38 C, tolerated fluctuation 3-5 K (Environmental Science and Engineering Magazine, 2020)"},
    "digester_thermophilic": {"t_required_c": 55.0, "basis": "operating range 50-55 C, tolerated fluctuation 1-2 K (same source)"},
    "absorption_cooling_single_effect": {"t_required_c": 70.0, "basis": "hot water 70-95 C for single-effect LiBr/water machines, COP about 0.7 (Energy Conversion and Management 2016); ASHRAE lists inputs as low as 88 C for waste-heat units"},
}
NOT_SOURCED = ("biosolids_drying", "brine_concentration")


def _check(series, name, n=None):
    if n is not None and len(series) != n:
        raise ValueError(name + " length mismatch")
    if any((not math.isfinite(x)) or x < 0 for x in series) and name != "supply_temp_c":
        raise ValueError(name + " must be finite and non-negative")


def match(supply_kw, supply_temp_c, demand_kw, t_required_c, dt_h=1.0, approach_k=5.0, storage_kwh=0.0, storage_loss_per_h=0.0, storage_power_kw=None, shift_h=0):
    """All series are per-step means over dt_h hours. shift_h delays the demand relative to supply (positive = demand later)."""
    n = len(supply_kw)
    _check(supply_kw, "supply_kw")
    _check(demand_kw, "demand_kw", n)
    if len(supply_temp_c) != n or dt_h <= 0 or storage_kwh < 0 or not 0 <= storage_loss_per_h < 1 or approach_k < 0:
        raise ValueError("bad inputs")
    if any(not math.isfinite(t) for t in supply_temp_c):
        raise ValueError("supply_temp_c must be finite")
    s = int(round(shift_h / dt_h))
    dem = [demand_kw[(i - s) % n] for i in range(n)]
    cap_power = storage_power_kw if storage_power_kw is not None else float("inf")
    store = 0.0
    delivered = qualified = useful = direct = from_store = surplus_lost = unmet = temp_lost = 0.0
    total_demand = sum(dem) * dt_h
    for i in range(n):
        p = supply_kw[i]
        delivered += p * dt_h
        ok = supply_temp_c[i] >= t_required_c + approach_k
        pq = p if ok else 0.0
        if not ok:
            temp_lost += p * dt_h
        qualified += pq * dt_h
        d = dem[i]
        use = min(pq, d)
        direct += use * dt_h
        extra, deficit = pq - use, d - use
        store *= (1.0 - storage_loss_per_h) ** dt_h
        if storage_kwh > 0 and ok:
            ch = min(extra, cap_power, (storage_kwh - store) / dt_h)
            store += ch * dt_h
            extra -= ch
        surplus_lost += extra * dt_h
        if storage_kwh > 0 and deficit > 0:
            dis = min(deficit, cap_power, store / dt_h)
            store -= dis * dt_h
            from_store += dis * dt_h
            deficit -= dis
        unmet += deficit * dt_h
    useful = direct + from_store
    return {"delivered_kwh": delivered, "temperature_disqualified_kwh": temp_lost, "qualified_kwh": qualified, "demand_kwh": total_demand,
            "useful_direct_kwh": direct, "useful_from_storage_kwh": from_store, "useful_kwh": useful, "surplus_not_used_kwh": surplus_lost, "unmet_demand_kwh": unmet,
            "useful_fraction_of_delivered": useful / delivered if delivered > 0 else None, "demand_coverage": useful / total_demand if total_demand > 0 else None,
            "temperature_qualified_share_of_delivered": qualified / delivered if delivered > 0 else None,
            "end_storage_kwh": store, "shift_h": shift_h}


def supply_from_it(it_kw, capture_frac, t_supply_c, n):
    if not (0 < capture_frac <= 1) or it_kw < 0:
        raise ValueError("capture fraction must be in (0, 1]")
    return [it_kw * capture_frac] * n, [t_supply_c] * n


def synthetic_demands(db_c, peak_kw):
    n = len(db_c)
    out = {}
    out["digester_mesophilic"] = [peak_kw["digester"] * min(1.0, max(0.35, (37.0 - t) / 37.0 + 0.35)) for t in db_c]
    out["digester_thermophilic"] = [x * 1.25 for x in out["digester_mesophilic"]]
    out["absorption_cooling_single_effect"] = [peak_kw["cooling"] * min(1.0, max(0.0, (t - 18.0) / 25.0)) for t in db_c]
    return out


def hours_pattern(n):
    return [(i % 24, (i // 24) % 7) for i in range(n)]


def sweep(db_c, it_kw=1000.0, capture=0.7, t_supplies=(40.0, 50.0, 60.0, 75.0, 90.0), peak_kw=None, storage_kwh=0.0):
    peak_kw = peak_kw or {"digester": 400.0, "cooling": 900.0}
    dem = synthetic_demands(db_c, peak_kw)
    rows = []
    for ts in t_supplies:
        sup, tsup = supply_from_it(it_kw, capture, ts, len(db_c))
        for name, spec in SOURCED_REQUIREMENTS.items():
            r = match(sup, tsup, dem[name], spec["t_required_c"], storage_kwh=storage_kwh, storage_loss_per_h=0.01 if storage_kwh else 0.0)
            rows.append({"label": "SYNTHETIC_SIM", "supply_temp_c": ts, "receiver": name, "required_c": spec["t_required_c"], "storage_kwh": storage_kwh, **{k: v for k, v in r.items() if k.startswith(("useful_fraction", "demand_cov", "temperature_q"))}})
    for name in NOT_SOURCED:
        rows.append({"label": "SYNTHETIC_SIM", "receiver": name, "status": "required temperature not sourced; caller must declare it"})
    return rows


def shift_sensitivity(supply_kw, supply_temp_c, demand_kw, t_required_c, shifts=(-6, -3, 0, 3, 6, 12)):
    rows = []
    for s in shifts:
        r = match(supply_kw, supply_temp_c, demand_kw, t_required_c, shift_h=s)
        rows.append({"shift_h": s, "useful_kwh": r["useful_kwh"], "useful_fraction_of_delivered": r["useful_fraction_of_delivered"], "demand_coverage": r["demand_coverage"]})
    return rows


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


def run(outdir, series_csv=None):
    """series_csv columns: supply_kw, supply_temp_c, demand_kw, t_required_c (hourly); without it a synthetic year is used."""
    os.makedirs(outdir, exist_ok=True)
    if series_csv:
        with open(series_csv, newline="") as f:
            rd = list(csv.DictReader(f))
        sup, tsup, dem = [float(r["supply_kw"]) for r in rd], [float(r["supply_temp_c"]) for r in rd], [float(r["demand_kw"]) for r in rd]
        write_csv(os.path.join(outdir, "receiver_match.csv"), [match(sup, tsup, dem, float(rd[0]["t_required_c"]))])
        write_csv(os.path.join(outdir, "receiver_shift_sensitivity.csv"), shift_sensitivity(sup, tsup, dem, float(rd[0]["t_required_c"])))
    else:
        import cooling_tradeoff_pairs as C
        db = [r["db"] for r in C.toy_climate_year()]
        write_csv(os.path.join(outdir, "receiver_sweep.csv"), sweep(db) + sweep(db, storage_kwh=2000.0))
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump({"script_sha256": h.hexdigest(), "sourced_requirements": SOURCED_REQUIREMENTS, "not_sourced": list(NOT_SOURCED), "tier": "A (assumed)"}, f, indent=1)


class Tests(unittest.TestCase):
    def test_useful_is_sum_of_min_times_dt(self):
        r = match([10, 10, 10, 10], [60] * 4, [5, 15, 10, 0], 40.0, dt_h=0.5, approach_k=0.0)
        self.assertAlmostEqual(r["useful_kwh"], (5 + 10 + 10 + 0) * 0.5)
        self.assertAlmostEqual(r["useful_fraction_of_delivered"], 12.5 / 20.0)
        self.assertAlmostEqual(r["demand_coverage"], 12.5 / 15.0)

    def test_supply_below_required_temperature_plus_approach_is_not_useful(self):
        r = match([10.0] * 4, [44.0] * 4, [10.0] * 4, 40.0, approach_k=5.0)
        self.assertEqual(r["useful_kwh"], 0.0)
        self.assertEqual(r["temperature_disqualified_kwh"], 40.0)
        self.assertEqual(match([10.0] * 4, [45.0] * 4, [10.0] * 4, 40.0, approach_k=5.0)["useful_kwh"], 40.0)

    def test_energy_balance_closes_without_and_with_storage(self):
        sup, ts = [20.0, 0.0, 20.0, 0.0, 20.0, 0.0], [60.0] * 6
        dem = [0.0, 15.0, 0.0, 15.0, 0.0, 15.0]
        a = match(sup, ts, dem, 40.0, approach_k=0.0)
        self.assertEqual(a["useful_kwh"], 0.0)
        b = match(sup, ts, dem, 40.0, approach_k=0.0, storage_kwh=30.0)
        self.assertGreater(b["useful_kwh"], 0.0)
        self.assertLessEqual(b["useful_kwh"], sum(sup))
        self.assertAlmostEqual(b["qualified_kwh"], b["useful_direct_kwh"] + b["surplus_not_used_kwh"] + b["useful_from_storage_kwh"] + b["end_storage_kwh"], places=9)

    def test_storage_losses_reduce_the_benefit(self):
        sup, ts, dem = [20.0, 0.0] * 20, [60.0] * 40, [0.0, 15.0] * 20
        a = match(sup, ts, dem, 40.0, approach_k=0.0, storage_kwh=30.0, storage_loss_per_h=0.0)
        b = match(sup, ts, dem, 40.0, approach_k=0.0, storage_kwh=30.0, storage_loss_per_h=0.3)
        self.assertGreater(a["useful_kwh"], b["useful_kwh"])

    def test_timing_shift_changes_the_useful_fraction(self):
        sup = [10.0 if 8 <= i % 24 < 16 else 0.0 for i in range(240)]
        dem = [10.0 if 8 <= i % 24 < 16 else 0.0 for i in range(240)]
        rows = {r["shift_h"]: r for r in shift_sensitivity(sup, [60.0] * 240, dem, 40.0, shifts=(0, 12))}
        self.assertAlmostEqual(rows[0]["useful_fraction_of_delivered"], 1.0)
        self.assertEqual(rows[12]["useful_kwh"], 0.0)

    def test_sweep_has_expected_temperature_gates_and_unsourced_sinks_are_not_filled(self):
        import cooling_tradeoff_pairs as C
        db = [r["db"] for r in C.toy_climate_year()][:2000]
        rows = sweep(db, t_supplies=(40.0, 60.0, 90.0))
        by = {(r.get("supply_temp_c"), r["receiver"]): r for r in rows}
        self.assertEqual(by[(40.0, "digester_mesophilic")]["useful_fraction_of_delivered"], 0.0)
        self.assertGreater(by[(60.0, "digester_mesophilic")]["useful_fraction_of_delivered"], 0.0)
        self.assertEqual(by[(60.0, "absorption_cooling_single_effect")]["useful_fraction_of_delivered"], 0.0)
        self.assertGreater(by[(90.0, "absorption_cooling_single_effect")]["useful_fraction_of_delivered"], 0.0)
        self.assertTrue(all("status" in r for r in rows if r["receiver"] in NOT_SOURCED))

    def test_validation(self):
        with self.assertRaises(ValueError):
            match([1.0], [50.0], [1.0, 2.0], 40.0)
        with self.assertRaises(ValueError):
            match([-1.0], [50.0], [1.0], 40.0)
        with self.assertRaises(ValueError):
            supply_from_it(1000.0, 0.0, 50.0, 3)

    def test_end_to_end(self):
        import tempfile
        d = tempfile.mkdtemp()
        run(d)
        self.assertTrue(os.path.exists(d + "/receiver_sweep.csv"))


if __name__ == "__main__":
    if len(sys.argv) in (2, 3):
        run(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
    else:
        unittest.main()
