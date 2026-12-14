#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Karma namespace non-interference audit.

Static: which files outside the companion side reference the `karma.deed` namespace?
Dynamic: do decision functions give identical outputs when only `karma.deed.*`
inputs are mutated, and do they never read those keys (trap mapping)?

All namespaces, paths, the mutation count, and the seed come from
policy/karma_noninterference_v1.aln. Nothing is defined here.

Limits: a finite number of mutations is not a proof; the trap sees reads through the
mapping only, not flows through files, globals, or other processes.

Run:  python3 tools/karma/karma_noninterference_audit.py --scan ROOT
      python3 tools/karma/karma_noninterference_audit.py --decision package.module:function
      python3 tools/karma/karma_noninterference_audit.py --selftest
"""
import argparse
import importlib
import random
import re
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path

DEFAULT_CONFIG = Path("policy/karma_noninterference_v1.aln")
SOURCE_SUFFIXES = {".py", ".lua", ".rego", ".aln", ".rs", ".json", ".md", ".toml"}


def load_config(path):
    t = re.sub(r"#.*", "", Path(path).read_text(encoding="utf-8"))
    def s(k):
        m = re.search(rf'{k}\s*=\s*"([^"]+)"', t)
        if not m:
            raise ValueError(f"missing {k}")
        return m.group(1)
    def lst(k):
        m = re.search(rf"{k}\s*=\s*\[(.*?)\]\s*;", t, re.S)
        if not m:
            raise ValueError(f"missing {k}")
        return re.findall(r'"([^"]+)"', m.group(1))
    def n(k):
        m = re.search(rf"{k}\s*=\s*([0-9]+)\s*;", t)
        if not m:
            raise ValueError(f"missing {k}")
        return int(m.group(1))
    cfg = {"deed": s("namespace_deed"), "risk": s("namespace_risk"),
           "companion": lst("companion_side_paths"), "definitions": lst("definition_paths"),
           "min_mutations": n("min_mutations_per_function"), "seed": n("seed")}
    if cfg["min_mutations"] < 1:
        raise ValueError("min_mutations_per_function must be positive")
    return cfg


def static_scan(root, cfg):
    root = Path(root)
    pat = re.compile(re.escape(cfg["deed"]) + "|" + re.escape(cfg["deed"].replace(".", "_")))
    findings = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in SOURCE_SUFFIXES:
            continue
        rel = p.relative_to(root).as_posix()
        if rel in cfg["definitions"] or any(rel.startswith(c) for c in cfg["companion"]):
            continue
        lines = [i for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
                 if pat.search(line)]
        if lines:
            findings.append((rel, lines))
    return findings


class TrapError(AssertionError):
    pass


class TrapMapping(Mapping):
    """Read-only input that raises if any key in the forbidden namespace is touched."""
    def __init__(self, data, prefix):
        self._d, self._p = dict(data), prefix

    def _bad(self, k):
        return isinstance(k, str) and k.startswith(self._p)

    def __getitem__(self, k):
        if self._bad(k):
            raise TrapError(f"read of forbidden key {k}")
        return self._d[k]

    def __iter__(self):
        if any(self._bad(k) for k in self._d):
            raise TrapError("enumeration of an input holding forbidden keys")
        return iter(self._d)

    def __len__(self):
        return len(self._d)


def sample_inputs(rng):
    base = {"tier": rng.randrange(0, 12), "level": rng.randrange(0, 12),
            "host_cap": rng.randrange(0, 14), "companion_cap": rng.randrange(0, 14),
            "host_request": rng.random() < 0.7, "compliance_met": rng.random() < 0.9,
            "la_observation_recorded": rng.random() < 0.9, "companion_decision": rng.choice(["admit", "hold"]),
            "companion_requirement_met": rng.random() < 0.8, "open_concern": rng.random() < 0.1}
    karma = lambda: {"karma.deed.note": "".join(rng.choice("abcdef") for _ in range(rng.randrange(0, 12))),
                     "karma.deed.ref": "%032x" % rng.getrandbits(128)}
    return base, karma(), karma()


def mutation_test(fn, n, seed, prefix):
    rng, bad, first = random.Random(seed), 0, None
    for _ in range(n):
        base, k1, k2 = sample_inputs(rng)
        try:
            a = fn(TrapMapping({**base, **k1}, prefix))
            b = fn(TrapMapping({**base, **k2}, prefix))
            if a != b:
                bad += 1
                first = first or "output changed when only karma.deed fields changed"
        except TrapError as e:
            bad += 1
            first = first or str(e)
    return bad, first


def clean_step(m):          # synthetic fixture: reads decision fields only
    ok = (m["host_request"] and m["compliance_met"] and m["la_observation_recorded"]
          and m["companion_decision"] == "admit" and m["companion_requirement_met"]
          and not m["open_concern"] and m["level"] + 1 <= min(m["host_cap"], m["companion_cap"]))
    return m["level"] + (1 if ok else 0)


def leaky_read(m):          # seeded defect: reads the deed namespace directly
    return clean_step(m) + (len(m.get("karma.deed.note", "")) % 2)


def leaky_copy(m):          # seeded defect: copies the whole input
    return clean_step(m) + (1 if dict(m).get("karma.deed.ref", "")[:1] == "a" else 0)


def selftest(cfg):
    bad = 0
    for label, fn, expect_clean in (("clean decision", clean_step, True),
                                    ("direct read leak", leaky_read, False),
                                    ("whole-input copy leak", leaky_copy, False)):
        v, first = mutation_test(fn, cfg["min_mutations"], cfg["seed"], cfg["deed"])
        ok = (v == 0) == expect_clean
        bad += not ok
        print(f"{label}: {cfg['min_mutations']} mutations, violations={v}, expected={'0' if expect_clean else '>0'} -> {'ok' if ok else 'WRONG'}")
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        for rel, text in (("policy/decide.lua", "local x = m['karma.deed.note']\n"),
                          ("companion/observe.py", "karma_deed = {}\n"),
                          ("spec/karma/Karma.md", "namespace karma.deed\n"),
                          ("policy/other.rego", "allow if true\n")):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        found = static_scan(root, cfg)
        ok = [f[0] for f in found] == ["policy/decide.lua"]
        bad += not ok
        print("static scan flags only the decision file:", ok)
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--scan")
    ap.add_argument("--decision", action="append", default=[])
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    try:
        cfg = load_config(args.config)
    except (OSError, ValueError) as e:
        print("REFUSED:", e, file=sys.stderr)
        return 2
    if args.selftest:
        return selftest(cfg)
    rc = 0
    if args.scan:
        found = static_scan(args.scan, cfg)
        print(f"files outside the companion side that reference {cfg['deed']}: {len(found)}")
        for rel, lines in found:
            print(f"  {rel}: lines {lines[:5]}")
        rc |= 1 if found else 0
    for spec in args.decision:
        mod, _, name = spec.partition(":")
        fn = getattr(importlib.import_module(mod), name)
        v, first = mutation_test(fn, cfg["min_mutations"], cfg["seed"], cfg["deed"])
        print(f"{spec}: {cfg['min_mutations']} mutations, violations={v}" + (f" ({first})" if first else ""))
        rc |= 1 if v else 0
    return rc


if __name__ == "__main__":
    sys.exit(main())
