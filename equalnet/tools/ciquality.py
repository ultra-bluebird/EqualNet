"""Advisory checks for the advisory CI itself: hash-pinned installs, resolved-set drift between runs, and an honest skip count.

Design proposal. The workflow is advisory and marked continue-on-error, so its summary is the only signal a reader gets. Three
questions are answered here, each as a small read-only check.
Lock file. A hash-pinned file passes only when every requirement is pinned with == and carries at least one SHA-256 hash, and
it has no editable install and no extra index, which is what pip's hash-checking mode needs for all requirements, including
transitive ones. This checks the file's form. It does not prove the hashes are the right ones, and it cannot make hashes: that needs
network access to the package index, for example pip-compile with generated hashes, on a machine that has it.
Runs. Two or more pip installation reports (pip install --dry-run --report FILE) are reduced to name and version, and any
difference between runs is reported as drift. Identical sets are the aim.
Skips. A run lists each check as pass, fail or skipped. The summary must state the skipped count and reasons, because a green run
with silent skips carries no signal. The skip rate is reported with a Wilson 95% interval.
Direction. Lower drift and a lower skip rate are better, and zero drift is the aim.

Usage:
  python ciquality.py --selftest
  python ciquality.py --lock FILE | --compare REPORT REPORT [REPORT ...] | --rows FILE
Exit codes: 0 clean, 1 findings or a failed self-test, 2 a usage or input error.
"""
import argparse
import json
import math
import re
import sys
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

MAXBYTES = 2_000_000
HASH = re.compile(r"--hash=sha256:([0-9a-fA-F]+)")
REQ = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9._+!]+)\s*(?:;[^-]*)?")


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_lock(text: str):
    entries, errors = [], []
    for raw in re.sub(r"\\\r?\n", " ", text).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(("-e ", "--editable")):
            errors.append(f"editable install cannot be hash-checked: {line[:60]}")
            continue
        if line.startswith(("--extra-index-url", "--index-url", "-i ")):
            errors.append(f"an index option widens where packages can come from: {line[:60]}")
            continue
        if line.startswith("-"):
            continue
        m = REQ.match(line)
        if not m:
            errors.append(f"not pinned with ==: {line[:60]}")
            continue
        hashes = HASH.findall(line)
        bad = [h for h in hashes if not re.fullmatch(r"[0-9a-fA-F]{64}", h)]
        if not hashes:
            errors.append(f"no hash for {m.group(1)}")
        if bad:
            errors.append(f"a hash for {m.group(1)} is not 64 hex digits")
        entries.append((norm(m.group(1)), m.group(2), [h.lower() for h in hashes]))
    if not entries and not errors:
        errors.append("the lock file lists no requirements")
    names = [n for n, _, _ in entries]
    errors += [f"{n} is listed twice" for n in sorted({n for n in names if names.count(n) > 1})]
    return entries, errors


def closure(root: str):
    seen, ranges, queue = {}, [], [root]
    while queue:
        name = queue.pop()
        key = norm(name)
        if key in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        seen[key] = dist.version
        for text in dist.requires or []:
            req = Requirement(text)
            if req.marker is not None and not req.marker.evaluate({"extra": ""}):
                continue
            ops = [s.operator for s in req.specifier]
            pinned = ops == ["=="] and not str(req.specifier).endswith(".*")
            ranges.append((key, norm(req.name), str(req.specifier) or "any version", pinned))
            queue.append(req.name)
    return seen, ranges


def parse_report(text: str) -> dict:
    doc = json.loads(text)
    if not isinstance(doc, dict) or not isinstance(doc.get("install"), list):
        raise ValueError("not a pip installation report")
    return {norm(i["metadata"]["name"]): i["metadata"]["version"] for i in doc["install"]}


def compare_runs(runs) -> dict:
    if len(runs) < 2:
        raise ValueError("compare needs at least two runs")
    names = sorted(set().union(*runs))
    diffs = [(n, [r.get(n) for r in runs]) for n in names if len({r.get(n) for r in runs}) > 1]
    return {"identical": not diffs, "differences": diffs}


def wilson(k: int, n: int, z: float = 1.96):
    if n < 1 or not 0 <= k <= n:
        raise ValueError("need 0 <= k <= n and n >= 1")
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def counts(rows):
    c = {"pass": 0, "fail": 0, "skipped": 0}
    for r in rows:
        if r.get("status") not in c:
            raise ValueError(f"unknown status {r.get('status')!r}")
        c[r["status"]] += 1
    return c


def render_summary(rows) -> str:
    c = counts(rows)
    n = sum(c.values())
    if n == 0:
        return "no checks ran"
    lo, hi = wilson(c["skipped"], n)
    lines = [f"{c['pass']} passed, {c['fail']} failed, {c['skipped']} skipped of {n} checks; skip rate {c['skipped'] / n:.1%} (95% interval {lo:.1%} to {hi:.1%})"]
    lines += [f"skipped: {r.get('check', '?')} because {r.get('reason') or 'no reason given'}" for r in rows if r["status"] == "skipped"]
    return "\n".join(lines)


def summary_flags(rows, summary: str) -> list:
    c, flags = counts(rows), []
    if sum(c.values()) == 0:
        flags.append("no checks ran, so a green job carries no signal")
    if c["skipped"] and not re.search(rf"\b{c['skipped']} skipped", summary):
        flags.append("the summary does not state the skipped count")
    if c["fail"] == 0 and c["skipped"] and c["skipped"] == sum(c.values()):
        flags.append("every check was skipped")
    flags += [f"a skip has no reason: {r.get('check', '?')}" for r in rows if r.get("status") == "skipped" and not r.get("reason")]
    return flags


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    h = "a" * 64
    good = f"pyyaml==6.0.2 \\\n    --hash=sha256:{h} \\\n    --hash=sha256:{'b' * 64}\njsonschema==4.23.0 --hash=sha256:{h}\n"
    entries, errors = parse_lock(good)
    expect("a fully pinned and hashed file passes and keeps two hashes for the first package", errors == [] and len(entries) == 2 and len(entries[0][2]) == 2)
    expect("a range, a missing hash, a short hash and an editable install are all reported", len(parse_lock(f"attrs>=22 --hash=sha256:{h}\njsonschema==4.23.0\nfoo==1 --hash=sha256:abc\n-e .\n")[1]) == 4)
    expect("an extra index and a duplicate package are reported", len(parse_lock(f"--extra-index-url https://x\nfoo==1 --hash=sha256:{h}\nfoo==2 --hash=sha256:{h}\n")[1]) == 2)
    expect("an empty file is reported", parse_lock("# nothing\n")[1] == ["the lock file lists no requirements"])
    seen, ranges = closure("jsonschema")
    names = {c for _, c, _, _ in ranges}
    expect("the installed jsonschema pulls in attrs, referencing, rpds-py and jsonschema-specifications", {"attrs", "referencing", "rpds-py", "jsonschema-specifications"} <= names and {"attrs", "referencing", "rpds-py", "jsonschema-specifications"} <= set(seen))
    expect("none of jsonschema's own requirements is pinned with ==, so a bare install can drift", not any(p for parent, _, _, p in ranges if parent == "jsonschema"))
    a = {"pkga": "1.0", "pkgb": "1.0"}
    b = {"pkga": "1.0", "pkgb": "1.1"}
    expect("identical runs are identical and a changed version or an added package is drift", compare_runs([a, dict(a)])["identical"] and compare_runs([a, b])["differences"] == [("pkgb", ["1.0", "1.1"])] and compare_runs([a, {**a, "pkgc": "2"}])["differences"] == [("pkgc", [None, "2"])])
    expect("a pip report is reduced to normalised names and versions", parse_report(json.dumps({"install": [{"metadata": {"name": "PyYAML", "version": "6.0.2"}}, {"metadata": {"name": "rpds_py", "version": "0.22"}}]})) == {"pyyaml": "6.0.2", "rpds-py": "0.22"})
    rows = [{"check": "schema", "status": "pass"}, {"check": "lua lessons", "status": "skipped", "reason": "lua is not installed"}, {"check": "yaml", "status": "pass"}, {"check": "policy", "status": "pass"}]
    text = render_summary(rows)
    expect("the summary states the counts, the skip rate and the reason", text.startswith("3 passed, 0 failed, 1 skipped of 4 checks; skip rate 25.0%") and "lua is not installed" in text)
    expect("a summary that hides the skip is flagged and a rendered one is not", summary_flags(rows, "all green") == ["the summary does not state the skipped count"] and summary_flags(rows, text) == [])
    expect("a run of only skips, an empty run and a skip without a reason are flagged", "every check was skipped" in summary_flags([{"check": "x", "status": "skipped", "reason": "r"}], "1 skipped") and summary_flags([], "") == ["no checks ran, so a green job carries no signal"] and "a skip has no reason: x" in summary_flags([{"check": "x", "status": "skipped"}], "1 skipped"))
    expect("the Wilson interval for 0 of 10 is 0 to 0.278", wilson(0, 10)[0] == 0.0 and abs(wilson(0, 10)[1] - 0.2776) < 1e-3)
    expect("bad input is refused", all(_raises(c) for c in (lambda: compare_runs([a]), lambda: parse_report("{}"), lambda: counts([{"status": "maybe"}]), lambda: wilson(2, 1))))
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory CI quality checks.")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--lock")
    parser.add_argument("--compare", nargs="+")
    parser.add_argument("--rows")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        def read(p):
            if Path(p).stat().st_size > MAXBYTES:
                raise ValueError(f"{p} is too large")
            return Path(p).read_text(encoding="utf-8")
        if args.lock:
            errors = parse_lock(read(args.lock))[1]
            print("\n".join(errors) if errors else "the lock file is fully pinned and hashed")
            return 1 if errors else 0
        if args.compare:
            result = compare_runs([parse_report(read(p)) for p in args.compare])
            print("identical resolved sets" if result["identical"] else "\n".join(f"{n}: {v}" for n, v in result["differences"]))
            return 0 if result["identical"] else 1
        if args.rows:
            rows = [json.loads(l) for l in read(args.rows).splitlines() if l.strip()]
            print(render_summary(rows))
            return 1 if summary_flags(rows, render_summary(rows)) else 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
