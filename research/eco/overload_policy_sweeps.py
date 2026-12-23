# SPDX-License-Identifier: MIT OR Apache-2.0
"""Overload simulation sweeps: how policy rankings change with capacity, outage length and burst size.

The original scenario's policy definitions were not found in the project files, so this module uses a
declared stand-in family (fifo_tail_drop, lifo_head_drop, priority_evict_lowest, earliest_deadline_discard)
behind a small interface; real policies can be added to POLICIES. Every run conserves the item count:
arrivals = served on time + served late + dropped on overflow + discarded as expired + left in queue.
Classes, deadlines, weights and buffer size are declared inputs, not measurements. SYNTHETIC_SIM. Tier A (assumed).
Standard library only.
"""
import csv, json, math, os, sys, random, hashlib, itertools, unittest

CFG = dict(seed=42, total_items=582, horizon=120, drain=80, buffer=60, burst_step=50, outage_start=40,
           class_share=(0.15, 0.45, 0.40), class_deadline=(6, 15, 40), class_weight=(10.0, 3.0, 1.0),
           capacities=(3, 4, 5, 6, 8), outages=(0, 10, 20, 40), bursts=(0, 50, 100, 200), base_capacity=4, base_outage=10, base_burst=50)


def make_items(cfg, burst):
    rng = random.Random(cfg["seed"])
    n_total, n_burst = cfg["total_items"], burst
    if not 0 <= n_burst <= n_total:
        raise ValueError("burst must lie in [0, total_items]")
    n_base = n_total - n_burst
    steps = [cfg["burst_step"]] * n_burst + [min(cfg["horizon"] - 1, int(i * cfg["horizon"] / max(1, n_base))) for i in range(n_base)]
    items = []
    for i, t in enumerate(sorted(steps)):
        r, cls = rng.random(), 0
        acc = 0.0
        for k, s in enumerate(cfg["class_share"]):
            acc += s
            if r < acc:
                cls = k
                break
        else:
            cls = len(cfg["class_share"]) - 1
        items.append({"id": i, "t": t, "cls": cls, "deadline": t + cfg["class_deadline"][cls]})
    return items


def pick_fifo(q, t): return min(range(len(q)), key=lambda i: (q[i]["t"], q[i]["id"]))
def pick_lifo(q, t): return max(range(len(q)), key=lambda i: (q[i]["t"], q[i]["id"]))
def pick_priority(q, t): return min(range(len(q)), key=lambda i: (q[i]["cls"], q[i]["t"], q[i]["id"]))
def pick_edf(q, t): return min(range(len(q)), key=lambda i: (q[i]["deadline"], q[i]["id"]))


def evict_arrival(q, new): return new
def evict_oldest(q, new): return min(q, key=lambda x: (x["t"], x["id"]))
def evict_lowest_priority(q, new): return max(q + [new], key=lambda x: (x["cls"], x["t"], x["id"]))
def evict_latest_deadline(q, new): return max(q + [new], key=lambda x: (x["deadline"], x["id"]))


POLICIES = {
    "fifo_tail_drop": (pick_fifo, evict_arrival, False),
    "lifo_head_drop": (pick_lifo, evict_oldest, False),
    "priority_evict_lowest": (pick_priority, evict_lowest_priority, False),
    "earliest_deadline_discard": (pick_edf, evict_latest_deadline, True),
}


def simulate(items, policy, capacity, outage_len, cfg):
    pick, evict, discard_expired = POLICIES[policy]
    q, by_t = [], {}
    for it in items:
        by_t.setdefault(it["t"], []).append(it)
    out = {"on_time": [0] * len(cfg["class_share"]), "late": [0] * len(cfg["class_share"]), "dropped": [0] * len(cfg["class_share"]), "expired": [0] * len(cfg["class_share"])}
    for t in range(cfg["horizon"] + cfg["drain"]):
        for it in by_t.get(t, []):
            if len(q) < cfg["buffer"]:
                q.append(it)
            else:
                victim = evict(q, it)
                if victim is it:
                    out["dropped"][it["cls"]] += 1
                else:
                    q.remove(victim)
                    out["dropped"][victim["cls"]] += 1
                    q.append(it)
        if discard_expired:
            keep = []
            for x in q:
                if x["deadline"] < t:
                    out["expired"][x["cls"]] += 1
                else:
                    keep.append(x)
            q = keep
        up = not (cfg["outage_start"] <= t < cfg["outage_start"] + outage_len)
        for _ in range(capacity if up else 0):
            if not q:
                break
            x = q.pop(pick(q, t))
            out["on_time" if t <= x["deadline"] else "late"][x["cls"]] += 1
    out["left"] = len(q)
    return out


def metrics(out, items, cfg):
    n = len(items)
    total = sum(out["on_time"]) + sum(out["late"]) + sum(out["dropped"]) + sum(out["expired"]) + out["left"]
    weights = cfg["class_weight"]
    max_w = sum(weights[it["cls"]] for it in items)
    score = sum(w * c for w, c in zip(weights, out["on_time"])) / max_w
    n_crit = sum(1 for it in items if it["cls"] == 0)
    return {"conserved": total == n, "accounted": total, "on_time": sum(out["on_time"]), "late": sum(out["late"]), "dropped": sum(out["dropped"]),
            "expired": sum(out["expired"]), "left_in_queue": out["left"], "weighted_on_time_score": score,
            "critical_on_time_fraction": out["on_time"][0] / n_crit if n_crit else None}


def ranks(scores):
    return {p: 1 + sum(1 for q in scores if scores[q] > scores[p] + 1e-12) for p in scores}


RANK_KEYS = ("rank_by_weighted_score", "rank_by_critical_on_time", "rank_by_any_service")


def sweep(cfg=CFG):
    rows = []
    for cap, outage, burst in itertools.product(cfg["capacities"], cfg["outages"], cfg["bursts"]):
        items = make_items(cfg, burst)
        res = {p: metrics(simulate(items, p, cap, outage, cfg), items, cfg) for p in POLICIES}
        r_w = ranks({p: res[p]["weighted_on_time_score"] for p in POLICIES})
        r_c = ranks({p: res[p]["critical_on_time_fraction"] or 0.0 for p in POLICIES})
        r_a = ranks({p: (res[p]["on_time"] + res[p]["late"]) / len(items) for p in POLICIES})
        for p in POLICIES:
            rows.append({"label": "SYNTHETIC_SIM", "capacity": cap, "outage_steps": outage, "burst_size": burst, "policy": p, "items": len(items),
                         "rank_by_weighted_score": r_w[p], "rank_by_critical_on_time": r_c[p], "rank_by_any_service": r_a[p],
                         **{k: v for k, v in res[p].items() if k != "accounted"}})
    return rows


def kendall_tau_b(a, b):
    keys = list(a)
    conc = disc = ta = tb = 0
    for x, y in itertools.combinations(keys, 2):
        da, db = a[x] - a[y], b[x] - b[y]
        if da == 0 and db == 0:
            continue
        if da == 0:
            ta += 1
        elif db == 0:
            tb += 1
        elif da * db > 0:
            conc += 1
        else:
            disc += 1
    den = math.sqrt((conc + disc + ta) * (conc + disc + tb))
    return (conc - disc) / den if den > 0 else None


def ranking_summary(rows, cfg=CFG, key="rank_by_weighted_score"):
    by = {}
    for r in rows:
        by.setdefault((r["capacity"], r["outage_steps"], r["burst_size"]), {})[r["policy"]] = r[key]
    base = by[(cfg["base_capacity"], cfg["base_outage"], cfg["base_burst"])]
    out = []
    for k, rk in sorted(by.items()):
        tops = sorted(p for p, v in rk.items() if v == 1)
        out.append({"capacity": k[0], "outage_steps": k[1], "burst_size": k[2], "top_policies": "|".join(tops), "tied_for_first": len(tops) > 1,
                    "kendall_tau_b_vs_baseline": kendall_tau_b(base, rk), "ranking_differs_from_baseline": any(base[p] != rk[p] for p in base), "metric": key})
    return out


def marginal_mean_ranks(rows, key="rank_by_weighted_score"):
    acc = {}
    for r in rows:
        for axis in ("capacity", "outage_steps", "burst_size"):
            acc.setdefault((axis, r[axis], r["policy"]), []).append(r[key])
    return [{"axis": a, "value": v, "policy": p, "mean_rank": sum(x) / len(x), "metric": key} for (a, v, p), x in sorted(acc.items())]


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
    rows = sweep(cfg)
    write_csv(os.path.join(outdir, "overload_sweep.csv"), rows)
    for key in RANK_KEYS:
        write_csv(os.path.join(outdir, "ranking_vs_baseline_%s.csv" % key), ranking_summary(rows, cfg, key))
        write_csv(os.path.join(outdir, "marginal_mean_ranks_%s.csv" % key), marginal_mean_ranks(rows, key))
    h = hashlib.sha256()
    with open(__file__, "rb") as f:
        h.update(f.read())
    manifest = {"script_sha256": h.hexdigest(), "config": cfg, "all_runs_conserve_items": all(r["conserved"] for r in rows), "runs": len(rows),
                "tier": "A (assumed)", "note": "stand-in policies; original scenario definitions not found in project files"}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


SMALL = dict(CFG, capacities=(3, 4, 8), outages=(0, 10), bursts=(0, 50))


class Tests(unittest.TestCase):
    def test_every_run_conserves_the_item_count(self):
        rows = sweep(SMALL)
        self.assertTrue(all(r["conserved"] for r in rows))
        self.assertTrue(all(r["items"] == 582 for r in rows))
        self.assertEqual(len(rows), 3 * 2 * 2 * len(POLICIES))

    def test_ample_capacity_serves_everything_on_time_and_all_policies_tie_for_first(self):
        cfg = dict(CFG, capacities=(40,), outages=(0,), bursts=(0,))
        rows = sweep(cfg)
        self.assertTrue(all(r["on_time"] == 582 for r in rows))
        self.assertTrue(all(r["weighted_on_time_score"] == 1.0 and r["rank_by_weighted_score"] == 1 for r in rows))

    def test_a_long_outage_loses_items_and_priority_protects_critical_items(self):
        cfg = dict(CFG, capacities=(5,), outages=(40,), bursts=(0,))
        rows = {r["policy"]: r for r in sweep(cfg)}
        self.assertTrue(all(r["dropped"] + r["left_in_queue"] + r["expired"] > 0 for r in rows.values()))
        self.assertGreaterEqual(rows["priority_evict_lowest"]["critical_on_time_fraction"], rows["fifo_tail_drop"]["critical_on_time_fraction"])

    def test_more_capacity_never_serves_fewer_items_in_total(self):
        by = {}
        for r in sweep(dict(CFG, capacities=(3, 4, 5, 6, 8), outages=(20,), bursts=(100,))):
            by.setdefault(r["policy"], []).append((r["capacity"], r["on_time"] + r["late"]))
        for p, v in by.items():
            v.sort()
            self.assertTrue(all(b[1] >= a[1] for a, b in zip(v, v[1:])), p)

    def test_ranking_depends_on_the_metric_and_on_the_scenario(self):
        rows = sweep(CFG)
        tops = {k: {t for r in ranking_summary(rows, CFG, k) for t in r["top_policies"].split("|") if not r["tied_for_first"]} for k in RANK_KEYS}
        self.assertGreaterEqual(len(set().union(*tops.values())), 2)
        any_service = {r["top_policies"] for r in ranking_summary(rows, CFG, "rank_by_any_service") if not r["tied_for_first"]}
        self.assertNotIn("earliest_deadline_discard", any_service)

    def test_baseline_ranking_has_no_ties_and_tau_b_handles_ties(self):
        base = [r for r in sweep(CFG) if (r["capacity"], r["outage_steps"], r["burst_size"]) == (4, 10, 50)]
        self.assertEqual(sorted(r["rank_by_weighted_score"] for r in base), [1, 2, 3, 4])
        self.assertEqual(kendall_tau_b({"a": 1, "b": 2, "c": 3}, {"a": 1, "b": 2, "c": 3}), 1.0)
        self.assertEqual(kendall_tau_b({"a": 1, "b": 2, "c": 3}, {"a": 3, "b": 2, "c": 1}), -1.0)
        self.assertIsNone(kendall_tau_b({"a": 1, "b": 1}, {"a": 1, "b": 1}))
        with self.assertRaises(ValueError):
            make_items(CFG, 583)

    def test_end_to_end(self):
        import tempfile
        d = tempfile.mkdtemp()
        man = run(d, SMALL)
        self.assertTrue(man["all_runs_conserve_items"])
        self.assertTrue(os.path.exists(d + "/overload_sweep.csv"))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        unittest.main()
