"""Advisory sensitivity study for two capped code-risk values: how much do caps and weights change the numbers and their order?

Design proposal. The supplied caps of 50 and 10 and weights of 0.5 are placeholders, and the two ALN files that define the metric were
not supplied, so the formula here is an assumed form and not the project's. Two code counts are normalised against a cap and
blended with a weight: r1 = min(m1 / cap1, 1), r2 = min(m2 / cap2, 1) and blend = w * r1 + (1 - w) * r2. The counts are stand-ins
that a Python source tree can supply: m1 counts calls to eval, exec, os.system, subprocess, pickle and marshal loaders, and m2 counts
bare handlers and handlers for BaseException.
Direction. Each value runs from 0 to 1 and lower is better. The numbers are descriptive. Nothing here awards, withholds or ranks
anyone on them, and a package's number says nothing about the people or beings who wrote or use it.
What is reported. The spread of each count, how many packages sit at a cap for each cap tried, how far the order of packages moves
when the caps and the weight change (Spearman rank correlation with the default), and how far the default value tracks plain size.
The packages are whatever open-source source trees are installed under the root, so the sample is not a sample of repositories.

Usage:
  python titansensitivity.py [--root PATH] [--max-packages N] [--selftest]
Exit codes: 0 success, 1 a self-test failed, 2 a usage or input error.
"""
import argparse
import ast
import math
import sys
import tempfile
import time
import warnings
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

RISKY_NAMES = {"eval", "exec"}
RISKY_ATTRS = {("os", "system"), ("subprocess", "run"), ("subprocess", "Popen"), ("subprocess", "call"), ("subprocess", "check_call"), ("subprocess", "check_output"), ("pickle", "load"), ("pickle", "loads"), ("marshal", "loads")}
DEFAULT = (50.0, 10.0, 0.5)
CAPS1, CAPS2, WEIGHTS = (10, 25, 50, 100, 200), (5, 10, 20, 40), (0.25, 0.5, 0.75)


def count_source(source: str):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(source)
    m1 = m2 = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id in RISKY_NAMES:
                m1 += 1
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and (f.value.id, f.attr) in RISKY_ATTRS:
                m1 += 1
        elif isinstance(node, ast.ExceptHandler) and (node.type is None or (isinstance(node.type, ast.Name) and node.type.id == "BaseException")):
            m2 += 1
    return source.count("\n") + 1, m1, m2


def scan_package(path: Path, max_bytes: int = 3_000_000):
    files = sorted(path.rglob("*.py"))
    if not files or sum(f.stat().st_size for f in files) > max_bytes:
        return None
    loc = m1 = m2 = bad = 0
    for f in files:
        try:
            a, b, c = count_source(f.read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, ValueError, RecursionError):
            bad += 1
            continue
        loc, m1, m2 = loc + a, m1 + b, m2 + c
    return {"name": path.name, "files": len(files), "unparsed": bad, "loc": loc, "m1": m1, "m2": m2}


def components(m1: float, m2: float, cap1: float, cap2: float):
    if cap1 <= 0 or cap2 <= 0 or m1 < 0 or m2 < 0 or not all(math.isfinite(x) for x in (m1, m2, cap1, cap2)):
        raise ValueError("caps must be positive and counts non-negative and finite")
    return min(m1 / cap1, 1.0), min(m2 / cap2, 1.0)


def blend(r1: float, r2: float, w: float) -> float:
    if not 0.0 <= w <= 1.0:
        raise ValueError("the weight is between 0 and 1")
    return w * r1 + (1.0 - w) * r2


def values(rows, cap1, cap2, w):
    return np.array([blend(*components(r["m1"], r["m2"], cap1, cap2), w) for r in rows])


def rank_corr(a, b):
    if np.ptp(a) == 0 or np.ptp(b) == 0:
        return float("nan")
    return float(spearmanr(a, b).correlation)


def study(rows):
    if len(rows) < 5:
        raise ValueError("need at least five packages")
    m1, m2, loc = (np.array([r[k] for r in rows], dtype=float) for k in ("m1", "m2", "loc"))
    base = values(rows, *DEFAULT)
    out = {"n": len(rows), "quantiles": {k: np.percentile(v, [0, 50, 90, 100]).tolist() for k, v in (("m1", m1), ("m2", m2), ("loc", loc))},
           "saturation1": {c: float(np.mean(m1 >= c)) for c in CAPS1}, "saturation2": {c: float(np.mean(m2 >= c)) for c in CAPS2}, "alt": [], "size_corr": rank_corr(base, loc)}
    for c1 in CAPS1:
        for c2 in CAPS2:
            for w in WEIGHTS:
                out["alt"].append(((c1, c2, w), rank_corr(base, values(rows, c1, c2, w))))
    return out


def selftest() -> int:
    failed = 0

    def expect(label, ok, detail=""):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    src = "import os, subprocess, pickle, ast\neval('1')\nexec('x')\nos.system('')\nsubprocess.run([])\npickle.loads(b'')\nast.literal_eval('1')\ntry:\n    pass\nexcept:\n    pass\ntry:\n    pass\nexcept BaseException:\n    pass\ntry:\n    pass\nexcept ValueError:\n    pass\n"
    loc, a, b = count_source(src)
    expect("the counter finds five risky calls and two broad handlers and ignores literal_eval and a specific handler", (a, b) == (5, 2), f"{a} and {b} over {loc} lines")
    expect("a count at or over its cap gives 1 and half the cap gives 0.5", components(500, 99, 50, 10) == (1.0, 1.0) and components(25, 5, 50, 10) == (0.5, 0.5))
    expect("the value rises with the count, falls with the cap and stays between 0 and 1", values([{"m1": 5, "m2": 1}], 50, 10, 0.5)[0] < values([{"m1": 6, "m2": 1}], 50, 10, 0.5)[0] and values([{"m1": 5, "m2": 1}], 100, 10, 0.5)[0] < values([{"m1": 5, "m2": 1}], 50, 10, 0.5)[0] and all(0 <= blend(*components(x, y, 50, 10), 0.5) <= 1 for x in (0, 7, 999) for y in (0, 3, 999)))
    expect("a weight of 1 gives the first component and 0 gives the second", blend(0.2, 0.9, 1.0) == 0.2 and blend(0.2, 0.9, 0.0) == 0.9)
    expect("identical values correlate at 1 and a constant gives undefined", rank_corr(np.array([1, 2, 3.0]), np.array([1, 2, 3.0])) == 1.0 and math.isnan(rank_corr(np.array([1, 1, 1.0]), np.array([1, 2, 3.0]))))
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "pkg"
        p.mkdir()
        (p / "a.py").write_text("eval('1')\n")
        (p / "b.py").write_text("def broken(:\n")
        r = scan_package(p)
        expect("a package scan counts what parses and reports a file that does not", r["m1"] == 1 and r["unparsed"] == 1 and r["files"] == 2)
        expect("a package that is too large or has no source is skipped", scan_package(p, max_bytes=1) is None and scan_package(Path(d)) is not None)
    rows = [{"m1": i * 3, "m2": i % 4, "loc": 1000 + 700 * i} for i in range(12)]
    s = study(rows)
    expect("the study returns a rank correlation for every cap and weight pair", len(s["alt"]) == len(CAPS1) * len(CAPS2) * len(WEIGHTS) and s["n"] == 12)
    expect("bad input is refused", all(_raises(c) for c in (lambda: components(1, 1, 0, 10), lambda: components(-1, 1, 50, 10), lambda: blend(0, 0, 1.5), lambda: study(rows[:3]), lambda: components(float("nan"), 1, 50, 10))))
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory sensitivity study for capped code-risk values.")
    parser.add_argument("--root")
    parser.add_argument("--max-packages", type=int, default=60)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    import site
    root = Path(args.root) if args.root else Path(site.getsitepackages()[0])
    if not root.is_dir() or args.max_packages < 5:
        print("input error: need a folder and at least five packages", file=sys.stderr)
        return 2
    rows, start = [], time.time()
    for p in sorted(root.iterdir()):
        if len(rows) >= args.max_packages or time.time() - start > 22:
            break
        if p.is_dir() and (p / "__init__.py").exists() and not p.name.startswith("_"):
            r = scan_package(p)
            if r:
                rows.append(r)
    try:
        s = study(rows)
    except ValueError as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    print(f"{s['n']} installed source trees under {root}, scanned in {time.time() - start:.1f} s")
    print("count | minimum | median | 90th percentile | maximum")
    for k, q in s["quantiles"].items():
        print(f"{k} | " + " | ".join(f"{v:.0f}" for v in q))
    print("share of packages at or over each cap, first count: " + ", ".join(f"{c}: {v:.0%}" for c, v in s["saturation1"].items()))
    print("share of packages at or over each cap, second count: " + ", ".join(f"{c}: {v:.0%}" for c, v in s["saturation2"].items()))
    good = [(k, v) for k, v in s["alt"] if not math.isnan(v)]
    worst = min(good, key=lambda kv: kv[1])
    print(f"rank correlation of the default blend with the {len(good)} other cap and weight pairs: minimum {worst[1]:.3f} at caps {worst[0][0]} and {worst[0][1]} and weight {worst[0][2]}, median {np.median([v for _, v in good]):.3f}")
    print(f"rank correlation of the default blend with lines of code: {s['size_corr']:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
