#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Delay-tolerant decision protocol simulation (object 45). [design] Three interest categories must concur, any affected category can
# block, and silence is never consent. One-way delays are in years, and a reply needs a round trip. All parameters are assumptions
# chosen for illustration, and the block probability is not an estimate of anything real. Fixed seed, no clock.

from __future__ import annotations

import random

DELAYS = (0, 40, 300)       # one-way years from the proposing site to each category
P_BLOCK = 0.05              # chance that a category blocks a proposal that affects it
T_QUORUM = 100              # years the quorum policy waits for replies
F_LOCAL = 0.7               # share of proposals that do not affect the farthest category


def simulate(delays=DELAYS, n=40000, p_block=P_BLOCK, t_quorum=T_QUORUM, seed=7) -> dict:
    rng = random.Random(seed)
    rtt = [2 * d for d in delays]
    far = max(range(len(delays)), key=lambda i: delays[i])
    s = {"b_missed_block": 0, "c_reversed": 0, "far_blocks": 0, "far_blocks_effective_b": 0, "a_wrong": 0}
    for _ in range(n):
        blocks = [rng.random() < p_block for _ in delays]
        final = "BLOCKED" if any(blocks) else "APPROVED"
        arrived = [i for i in range(len(delays)) if rtt[i] <= t_quorum]
        quorum = "APPROVED" if len(arrived) >= 2 and not any(blocks[i] for i in arrived) else "BLOCKED"
        if quorum == "APPROVED" and final == "BLOCKED":
            s["b_missed_block"] += 1
            s["c_reversed"] += 1
        if blocks[far]:
            s["far_blocks"] += 1
            if quorum == "BLOCKED":
                s["far_blocks_effective_b"] += 1
        if final == "APPROVED" and any(blocks):
            s["a_wrong"] += 1
    lat_quorum = max(rtt[i] for i in range(len(delays)) if rtt[i] <= t_quorum)
    return {"n": n, "wait_all_latency": max(rtt), "quorum_latency": lat_quorum,
            "scoped_mean_latency": F_LOCAL * lat_quorum + (1 - F_LOCAL) * max(rtt),
            "quorum_missed_block_rate": s["b_missed_block"] / n, "provisional_reversal_rate": s["c_reversed"] / n,
            "far_block_effective_rate_quorum": s["far_blocks_effective_b"] / max(1, s["far_blocks"]), "wait_all_wrong": s["a_wrong"]}


def run_checks() -> tuple:
    out, r = [], simulate()
    expected = (1 - P_BLOCK) ** 2 * P_BLOCK
    out.append(("wait-for-all never lets a block be missed", r["wait_all_wrong"] == 0))
    out.append(("wait-for-all latency is the longest round trip, 600 years", r["wait_all_latency"] == 600))
    out.append(("quorum with a timeout decides in 80 years but misses the far category's block at about the expected rate",
                r["quorum_latency"] == 80 and abs(r["quorum_missed_block_rate"] - expected) < 0.006))
    out.append(("under the quorum policy the far category's block takes effect in only about a tenth of cases where it blocks",
                r["far_block_effective_rate_quorum"] < 0.15))
    out.append(("provisional decisions are reversed at the same rate the quorum policy would have missed blocks",
                r["provisional_reversal_rate"] == r["quorum_missed_block_rate"]))
    out.append(("scoping splits latency between the quorum and wait-for-all cases", abs(r["scoped_mean_latency"] - (0.7 * 80 + 0.3 * 600)) < 1e-9))
    r2 = simulate(delays=(300, 0, 40))
    out.append(("relabelling which category is far changes no measure", all(abs(r2[k] - r[k]) < 0.006 for k in ("quorum_missed_block_rate", "provisional_reversal_rate")) and r2["wait_all_latency"] == 600))
    out.append(("the same seed gives the same result", simulate() == r))
    return out, r


def main() -> int:
    results, r = run_checks()
    failed = [n for n, ok in results if not ok]
    print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
