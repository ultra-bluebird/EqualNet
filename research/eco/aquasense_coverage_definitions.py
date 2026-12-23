# SPDX-License-Identifier: MIT OR Apache-2.0
"""Coverage definitions for the AquaSense-ICS real recording.

Enumerates candidate definitions of "coverage", reports which reproduce a computed figure and a
requested figure, and sweeps gap exclusion. Reads fused_data.csv (real rows) and optionally splits.json.
Builds on aquasense_closure_replay.py and aquasense_replay_sensitivity.py (same folder).
Standard library only. Descriptive arithmetic on timestamps; no thresholds and no claims about quality.
"""
import csv, json, math, os, sys, hashlib, unittest
import aquasense_closure_replay as R
import aquasense_replay_sensitivity as S

TARGETS = {"computed_reported": 0.259, "requested": 0.315}
TOL = 0.0006
GAP_THRESHOLDS = (2, 5, 10, 30, 60, 300, 3600)


def count_all_rows(path):
    with open(path, newline="") as f:
        return sum(1 for _ in csv.DictReader(f))


def prepare(rows):
    ts = [d["t"] for d in rows]
    if any(b < a for a, b in zip(ts, ts[1:])):
        raise ValueError("timestamps are not sorted")
    if len(ts) < 3:
        raise ValueError("need at least three rows")
    return ts


def definitions(rows, total_rows_all_origins=None):
    ts = prepare(rows)
    n, span = len(rows), ts[-1] - ts[0]
    fence = span + 1.0
    dts = [b - a for a, b in zip(ts, ts[1:])]
    med_dt = R.med(dts)
    wq = lambda d: all(d[c] is not None for c in R.WQ)
    allc = lambda d: all(d[c] is not None for c in R.CH)
    st = lambda d: all(d[R.STATE[c]] is not None for c in R.WQ)
    out = [
        ("rows_over_span", "n / (t_last - t_first)", n, span),
        ("rows_over_inclusive_span", "n / (t_last - t_first + 1)", n, fence),
        ("unique_whole_seconds_over_inclusive_span", "|{floor(t)}| / (span + 1)", len({int(t // 1) for t in ts}), fence),
        ("rows_over_expected_at_median_interval", "n / (span / median_dt + 1)", n, span / med_dt + 1.0 if med_dt > 0 else float("nan")),
        ("rows_all_water_quality_present_over_inclusive_span", "rows with Cl_J3, TURB_J3, Cl_J7, TURB_J7 / (span + 1)", sum(1 for d in rows if wq(d)), fence),
        ("rows_all_eight_channels_present_over_inclusive_span", "rows with all eight scored channels / (span + 1)", sum(1 for d in rows if allc(d)), fence),
        ("rows_with_state_columns_over_inclusive_span", "rows with all four EPANET-state columns / (span + 1)", sum(1 for d in rows if st(d)), fence),
        ("rows_turb_j3_present_over_inclusive_span", "rows with TURB_J3 / (span + 1)", sum(1 for d in rows if d["TURB_J3"] is not None), fence),
    ]
    for g in GAP_THRESHOLDS:
        excl = sum(dt - 1.0 for dt in dts if dt > g)
        out.append(("rows_over_span_excluding_gaps_gt_%ds" % g, "n / (span + 1 - sum(dt - 1 for dt > %d))" % g, n, fence - excl))
    if total_rows_all_origins is not None:
        out.append(("all_origin_rows_over_inclusive_span", "all rows in the file / (span + 1)", total_rows_all_origins, fence))
    rows_out = []
    for name, formula, num, den in out:
        cov = num / den if den and den > 0 else None
        r = {"definition": name, "formula": formula, "numerator": num, "denominator_s": den, "coverage": cov}
        for k, t in TARGETS.items():
            r["matches_" + k] = cov is not None and abs(cov - t) <= TOL
        rows_out.append(r)
    return rows_out


def implied(rows):
    ts = prepare(rows)
    n, fence = len(rows), ts[-1] - ts[0] + 1.0
    dts = [b - a for a, b in zip(ts, ts[1:])]
    out = []
    for k, t in TARGETS.items():
        den = n / t
        need = fence - den
        out.append({"target": k, "target_coverage": t, "rows": n, "implied_denominator_s": den, "implied_excluded_s": need,
                    "span_plus_one_s": fence, "largest_single_gap_missing_s": max(dts) - 1.0 if dts else None,
                    "excluded_s_if_all_gaps_gt_60s_removed": sum(dt - 1.0 for dt in dts if dt > 60),
                    "excluding_all_gaps_gt_60s_overshoots_target": sum(dt - 1.0 for dt in dts if dt > 60) > need + 1e-9})
    return out


def gap_exclusion_sweep(rows):
    ts = prepare(rows)
    n, fence = len(rows), ts[-1] - ts[0] + 1.0
    gaps = sorted(b - a - 1.0 for a, b in zip(ts, ts[1:]) if b - a > 1.0)
    out = [{"order": "none", "gaps_excluded": 0, "excluded_s": 0.0, "coverage": n / fence}]
    for order, seq in (("largest_first", gaps[::-1]), ("smallest_first", gaps)):
        excl = 0.0
        for j, g in enumerate(seq, 1):
            excl += g
            cov = n / (fence - excl) if fence - excl > 0 else None
            r = {"order": order, "gaps_excluded": j, "gap_size_just_excluded_s": g, "excluded_s": excl, "coverage": cov}
            for k, t in TARGETS.items():
                r["matches_" + k] = cov is not None and abs(cov - t) <= TOL
            out.append(r)
    return out


def per_split(part):
    out = []
    for s, rows in part.items():
        if len(rows) < 3:
            continue
        ts = prepare(rows)
        out.append({"split": s, "rows": len(rows), "span_s": ts[-1] - ts[0], "coverage_inclusive_span": len(rows) / (ts[-1] - ts[0] + 1.0)})
    return out


def run_coverage(fused, splits, outdir):
    rows = R.load(fused)
    os.makedirs(outdir, exist_ok=True)
    defs = definitions(rows, count_all_rows(fused))
    S.write_csv(os.path.join(outdir, "coverage_definitions.csv"), defs)
    S.write_csv(os.path.join(outdir, "coverage_implied_denominators.csv"), implied(rows))
    S.write_csv(os.path.join(outdir, "coverage_gap_exclusion_sweep.csv"), gap_exclusion_sweep(rows))
    S.write_csv(os.path.join(outdir, "coverage_by_split.csv"), per_split(S.split_parts(rows, splits)))
    manifest = {"inputs_sha256": {os.path.basename(p): R.sha(p) for p in (fused, splits)}, "script_sha256": R.sha(__file__),
                "targets": TARGETS, "tolerance_abs": TOL,
                "definitions_matching": {k: [d["definition"] for d in defs if d["matches_" + k]] for k in TARGETS},
                "tier": "A (assumed); descriptive arithmetic only"}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


def synth_rows(times):
    base = {c: 1.0 for c in R.CH}
    base.update({v: 1.0 for v in R.STATE.values()})
    return [dict(base, t=float(t), atype="none", ftype="none", aid=0) for t in times]


class Tests(unittest.TestCase):
    def test_known_gap_arithmetic(self):
        times = [t for t in range(100) if not 40 <= t < 60]
        rows = synth_rows(times)
        by = {d["definition"]: d for d in definitions(rows)}
        self.assertAlmostEqual(by["rows_over_inclusive_span"]["coverage"], 0.8)
        self.assertAlmostEqual(by["rows_over_span_excluding_gaps_gt_10s"]["coverage"], 1.0)
        self.assertAlmostEqual(by["rows_over_span_excluding_gaps_gt_60s"]["coverage"], 0.8)
        imp = implied(rows)
        self.assertAlmostEqual(imp[0]["implied_denominator_s"], 80 / 0.259)
        sweep = gap_exclusion_sweep(rows)
        self.assertEqual(len(sweep), 3)
        self.assertAlmostEqual(sweep[1]["coverage"], 1.0)
        self.assertEqual({r["order"] for r in sweep}, {"none", "largest_first", "smallest_first"})

    def test_reported_figure_arithmetic(self):
        n, span = 23688, 91312.0
        self.assertAlmostEqual(n / (span + 1.0), 0.2594, places=3)
        self.assertLess(n / (span + 1.0 - 36357.0), 1.0)
        self.assertGreater(n / (span + 1.0 - 36357.0), 0.43)

    def test_match_flags_use_tolerance(self):
        times = [0.0, 999.0] + [1.0 + i * (997.0 / 256) for i in range(257)]
        rows = synth_rows(sorted(times))
        by = {d["definition"]: d for d in definitions(rows)}
        self.assertEqual(len(rows), 259)
        self.assertTrue(by["rows_over_inclusive_span"]["matches_computed_reported"])
        self.assertFalse(by["rows_over_inclusive_span"]["matches_requested"])
        self.assertTrue(implied(rows)[0]["excluding_all_gaps_gt_60s_overshoots_target"] is False)

    def test_unsorted_timestamps_rejected(self):
        with self.assertRaises(ValueError):
            definitions(synth_rows([0, 2, 1, 3]))

    def test_end_to_end_files(self):
        import tempfile
        from datetime import datetime
        d = tempfile.mkdtemp()
        times = [t for t in range(300) if not 100 <= t < 140]
        cols = ["timestamp", "origin", "attack_id", "attack_type", "fault_type"] + list(R.CH) + list(R.STATE.values())
        with open(d + "/f.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(cols)
            for origin in ("real", "timegan"):
                for t in times:
                    w.writerow([datetime.fromtimestamp(1000 + t).isoformat(sep=" ") if origin == "real" else "", origin, 0, "none", "none"]
                               + [1.0] * (len(R.CH) + len(R.STATE)))
        spl = {"n_real_samples": len(times), "chronological": {"train": {"row_start": 0, "row_end_exclusive": 100},
               "val": {"row_start": 100, "row_end_exclusive": 180}, "test": {"row_start": 180, "row_end_exclusive": len(times)}}}
        with open(d + "/s.json", "w") as f:
            json.dump(spl, f)
        man = run_coverage(d + "/f.csv", d + "/s.json", d + "/out")
        self.assertTrue(os.path.exists(d + "/out/coverage_definitions.csv"))
        self.assertIn("computed_reported", man["definitions_matching"])


if __name__ == "__main__":
    if len(sys.argv) == 4:
        run_coverage(*sys.argv[1:4])
    else:
        unittest.main()
