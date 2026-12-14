"""Offline experiment: does a hash-pinned install stay put when a newer release appears, and does pip refuse a bad or incomplete lock?

Design proposal. It builds three tiny wheels in a temporary folder with the local setuptools, so it needs no network and touches
nothing outside that folder. Package pkga requires pkgb at 1.0 or newer. Two local indexes are used: the first holds pkgb 1.0 only
and the second also holds pkgb 1.1. It then runs pip with installation reports, a hash lock, a wrong hash and a lock that leaves out the
transitive package, and prints what pip did. The expectations are about pip's behaviour on this machine, not about any package index.

Usage:
  python pinexperiment.py
Exit codes: 0 every expectation held, 1 one did not, 2 the wheels could not be built.
"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def pip(*args):
    r = subprocess.run([sys.executable, "-m", "pip", "--disable-pip-version-check", *args], capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def build(root: Path, wheels: Path, name: str, version: str, requires):
    src = root / f"{name}-{version}-src"
    (src / name).mkdir(parents=True)
    (src / name / "__init__.py").write_text(f"VERSION = '{version}'\n")
    (src / "pyproject.toml").write_text(f'[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n[project]\nname = "{name}"\nversion = "{version}"\ndependencies = {json.dumps(requires)}\n')
    code, out = pip("wheel", "--no-deps", "--no-build-isolation", "--no-index", "-w", str(wheels), str(src))
    if code:
        raise RuntimeError(out[-400:])


def resolved(report: Path) -> dict:
    return {i["metadata"]["name"]: i["metadata"]["version"] for i in json.loads(report.read_text())["install"]}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="pinexp"))
    try:
        w1, w2 = root / "w1", root / "w2"
        w1.mkdir(); w2.mkdir()
        try:
            build(root, w1, "pkgb", "1.0", [])
            build(root, w1, "pkga", "1.0", ["pkgb>=1.0"])
            build(root, root / "extra", "pkgb", "1.1", [])
        except (RuntimeError, OSError) as err:
            print("could not build the wheels:", err)
            return 2
        for f in list(w1.iterdir()) + list((root / "extra").iterdir()):
            shutil.copy(f, w2 / f.name)
        reports = []
        for i, index in enumerate((w1, w2), 1):
            rep = root / f"r{i}.json"
            code, out = pip("install", "--dry-run", "--ignore-installed", "--report", str(rep), "--no-index", "--find-links", str(index), "pkga")
            reports.append(resolved(rep) if code == 0 else {"error": out[-200:]})
        pkga, pkgb = next(w1.glob("pkga-*.whl")), next(w1.glob("pkgb-1.0*.whl"))
        lock = f"pkga==1.0 --hash=sha256:{digest(pkga)}\npkgb==1.0 --hash=sha256:{digest(pkgb)}\n"
        results = []

        def attempt(label, text, expect_ok):
            lockfile = root / "lock.txt"
            lockfile.write_text(text)
            target = root / f"t{len(results)}"
            code, out = pip("install", "--no-index", "--find-links", str(w2), "--require-hashes", "--target", str(target), "-r", str(lockfile))
            version = next(iter(target.glob("pkgb/__init__.py")), None)
            results.append((label, code == 0, expect_ok, (version.read_text().strip() if version else "not installed"), ([l for l in re.sub(r"\x1b\[[0-9;]*m", "", out).splitlines() if l.strip()] or [""])[-1].strip()[:90]))

        attempt("hash lock with both packages, the newer pkgb 1.1 on the index", lock, True)
        attempt("one hash changed", lock.replace(digest(pkga)[:8], "00000000", 1), False)
        attempt("pkgb left out of the lock", lock.splitlines()[0] + "\n", False)
        code, out = pip("install", "--no-index", "--find-links", str(w2), "--target", str(root / "range"), "pkga")
        range_version = (root / "range" / "pkgb" / "__init__.py").read_text().strip() if code == 0 else "failed"
        print("run | resolved set")
        print(f"first index (pkgb 1.0 only) | {reports[0]}")
        print(f"second index (pkgb 1.1 added) | {reports[1]}")
        print("install | succeeded | expected | pkgb installed | last line from pip")
        for label, ok, want, version, last in results:
            print(f"{label} | {ok} | {want} | {version} | {last}")
        print(f"unpinned pkga on the second index | pkgb installed {range_version}")
        held = (reports[0] != reports[1] and results[0][1] and "1.0" in results[0][3] and all(ok == want for _, ok, want, _, _ in results) and "1.1" in range_version)
        print("every expectation held" if held else "an expectation did not hold")
        return 0 if held else 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
