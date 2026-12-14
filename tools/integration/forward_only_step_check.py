#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Exhaustive check of the forward-only integration step and concern hold.

State: (tier, level, host_cap, companion_cap, concern_phase), phase 0 none, 1 window, 2 elapsed.
Events: tier grant, cap changes (any value, including below the current level), advance attempts
with every combination of the five boolean inputs, record concern, window tick, and close by a coalition.

Checks run over every state in the bounded product, not only reachable states, so each property
is inductive on the bounds. Bounds, requirements, and closure options are loaded from
policy/forward_only_step_v1.aln. This is a model of stated rules only; a bounded check is not a proof
for unbounded ranges.

Run:  python3 tools/integration/forward_only_step_check.py [--shard PATH]
"""
import argparse
import itertools
import re
import sys
from collections import deque
from pathlib import Path

DEFAULT_SHARD = Path("policy/forward_only_step_v1.aln")
FLAGS = ("host_request", "compliance_met", "la_observation_recorded", "companion_admit", "requirement_met")


def load(path):
    t = re.sub(r"(?m)#.*$", "", Path(path).read_text(encoding="utf-8"))

    def block(name):
        m = re.search(rf"\b{name}\s*=\s*\{{(.*?)\}};", t, re.S)
        if not m:
            raise ValueError(f"block missing: {name}")
        return m.group(1)

    model = {k: int(v) for k, v in re.findall(r"(\w+)\s*=\s*([0-9]+)\s*;", block("model"))}
    opts = {k: re.findall(r'"(\w+)"', v) for k, v in re.findall(r"(\w+)\s*=\s*\[(.*?)\]\s*;", block("closure_options"))}
    for k in ("tier_max", "level_max", "cap_max"):
        if k not in model or model[k] < 1:
            raise ValueError(f"model bound missing: {k}")
    if set(opts) != {"companion", "local_authority", "both", "either"}:
        raise ValueError("closure_options incomplete")
    return model, opts


class Model:
    def __init__(self, bounds, permitted, mutant=None):
        self.T, self.Lmax, self.C = bounds["tier_max"], bounds["level_max"], bounds["cap_max"]
        self.permitted, self.mutant = set(permitted), mutant

    def states(self):
        return itertools.product(range(self.T + 1), range(self.Lmax + 1), range(self.C + 1),
                                 range(self.C + 1), range(3))

    def events(self):
        out = [("grant",), ("record",), ("tick",)]
        out += [("hcap", x) for x in range(self.C + 1)] + [("ccap", x) for x in range(self.C + 1)]
        out += [("advance", f) for f in itertools.product((False, True), repeat=len(FLAGS))]
        out += [("close", c) for c in ("comp", "la", "both")]
        return out

    def step(self, s, ev):
        tau, L, h, c, H = s
        k = ev[0]
        if k == "grant":
            return ((tau + 1, L, h, c, H), True) if tau < self.T else (s, False)
        if k in ("hcap", "ccap"):
            h2, c2 = (ev[1], c) if k == "hcap" else (h, ev[1])
            L2 = min(L, min(h2, c2)) if self.mutant == "cap_clamps_level" else L
            return (tau, L2, h2, c2, H), True
        if k == "advance":
            idle = H == 0 or self.mutant == "advance_ignores_concern"
            if all(ev[1]) and idle and L < self.Lmax and L + 1 <= min(h, c):
                return (tau, L + 1, h, c, H), True
            return s, False
        if k == "record":
            if H == 0:
                return (tau, max(L - 1, 0) if self.mutant == "record_reduces" else L, h, c, 1), True
            return s, False
        if k == "tick":
            return ((tau, L, h, c, 2), True) if H == 1 else (s, False)
        if k == "close":
            return ((tau, L, h, c, 0), True) if H == 2 and ev[1] in self.permitted else (s, False)
        return s, False


def inductive(m):
    found, n, below = {}, 0, 0
    for s in m.states():
        tau, L, h, c, H = s
        if L > min(h, c):
            below += 1
        for ev in m.events():
            s2, ok = m.step(s, ev)
            n += 1
            tau2, L2 = s2[0], s2[1]
            msgs = []
            if tau2 < tau or L2 < L:
                msgs.append("tier or level decreased")
            if L2 > L + 1:
                msgs.append("level rose by more than one")
            if not ok and s2 != s:
                msgs.append("denied event changed state")
            if ev[0] != "advance" and L2 > L:
                msgs.append("level rose outside an advance")
            if ev[0] != "grant" and tau2 != tau:
                msgs.append("tier changed outside a grant")
            if ev[0] in ("record", "tick", "close", "hcap", "ccap") and (tau2, L2) != (tau, L):
                msgs.append("concern or cap event changed tier or level")
            if ev[0] == "advance" and ok and not (all(ev[1]) and H == 0 and L + 1 <= min(h, c)):
                msgs.append("advance accepted without every requirement")
            if ev[0] == "close" and ok and (H != 2 or ev[1] not in m.permitted):
                msgs.append("concern closed outside the window rule or the permitted closers")
            for msg in msgs:
                found.setdefault(msg, (s, ev))
    return {"transitions": n, "cap_below_level_states": below, "findings": found}


def reachable(m):
    start = (0, 0, m.C, m.C, 0)
    seen, q = {start}, deque([start])
    while q:
        s = q.popleft()
        for ev in m.events():
            s2, _ = m.step(s, ev)
            if s2 not in seen:
                seen.add(s2)
                q.append(s2)
    return len(seen)


def sequences(m):
    kinds = ("record", "tick", "close", "advance", "cap_lower", "grant")
    close_c = sorted(m.permitted)[0]
    macro = {"record": [("record",)], "tick": [("tick",)], "close": [("close", close_c)],
             "advance": [("advance", (True,) * len(FLAGS))], "cap_lower": [("hcap", 0), ("ccap", 0)],
             "grant": [("grant",)]}
    bad, n = 0, 0
    starts = [s for s in m.states() if s[4] == 0]
    for order in itertools.permutations(kinds):
        for s0 in starts:
            s, n = s0, n + 1
            for kind in order:
                for ev in macro[kind]:
                    s2, ok = m.step(s, ev)
                    if s2[0] < s[0] or s2[1] < s[1]:
                        bad += 1
                    if kind != "advance" and s2[1] > s[1]:
                        bad += 1
                    if kind == "advance" and s[4] != 0 and s2[1] > s[1]:
                        bad += 1
                    s = s2
    return n, bad


def liveness(bounds, opts):
    rows = {}
    scenarios = {"both responsive": {"comp", "la"}, "companion only": {"comp"},
                 "local authority only": {"la"}, "neither": set()}
    for name, coalition in opts.items():
        m = Model(bounds, coalition)
        for sc, resp in scenarios.items():
            allowed = {c for c in coalition if (c == "both" and resp == {"comp", "la"}) or c in resp}
            ok = True
            for s0 in (s for s in m.states() if s[4] != 0):
                seen, q, hit = {s0}, deque([s0]), False
                while q and not hit:
                    s = q.popleft()
                    for ev in [("tick",)] + [("close", c) for c in allowed]:
                        s2, accepted = m.step(s, ev)
                        if accepted and s2[4] == 0:
                            hit = True
                        if s2 not in seen:
                            seen.add(s2)
                            q.append(s2)
                ok &= hit
            rows.setdefault(name, {})[sc] = ok
    return rows, list(scenarios)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", default=str(DEFAULT_SHARD))
    a = ap.parse_args(argv)
    try:
        bounds, opts = load(a.shard)
    except (OSError, ValueError) as e:
        print("REFUSED:", e, file=sys.stderr)
        return 2
    rc = 0
    n_states = sum(1 for _ in Model(bounds, ["comp"]).states())
    print(f"bounds: tier 0..{bounds['tier_max']}, level 0..{bounds['level_max']}, caps 0..{bounds['cap_max']}; {n_states} states")
    for name, coalition in opts.items():
        m = Model(bounds, coalition)
        r = inductive(m)
        rc |= bool(r["findings"])
        print(f"policy {name:>15}: {r['transitions']} transitions, states with cap below level: "
              f"{r['cap_below_level_states']}, violations: {len(r['findings'])}")
    m = Model(bounds, opts["either"])
    print("reachable states from the initial state:", reachable(m))
    n, bad = sequences(m)
    rc |= bad > 0
    print(f"event orderings: 720 orderings x initial states = {n} trajectories, violations: {bad}")
    for label in ("record_reduces", "advance_ignores_concern", "cap_clamps_level"):
        f = inductive(Model(bounds, opts["either"], label))["findings"]
        print(f"seeded defect [{label}] caught: {bool(f)}")
        rc |= not f
    rows, scs = liveness(bounds, opts)
    print("closure reachable from every open concern (yes/no):")
    print(f"{'policy':>16} | " + " | ".join(f"{s:>20}" for s in scs))
    for name, r in rows.items():
        print(f"{name:>16} | " + " | ".join(f"{'yes' if r[s] else 'no':>20}" for s in scs))
    return rc


if __name__ == "__main__":
    sys.exit(main())
