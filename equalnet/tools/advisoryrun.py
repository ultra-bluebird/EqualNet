"""Advisory checks: read-only, never fails the build and takes no external action.

It runs a fixed list of local checks, audits the workflow files for unsafe patterns, and replays the
teaching lessons. Before a lesson is replayed, the corpus checks must accept it, and a refused lesson is
reported but not run. A replayed lesson must return the exact exit code it expects: expectedexit when
given, otherwise 0 for pass and 1 for fail. Exit code 2 (malformed input) and any crash with a traceback
therefore never count as an expected failure.
Results are printed as a Markdown table and, when a summary file is given or the
environment names one, appended there. A tool that is not installed is reported as skipped.

Usage:
  python advisoryrun.py [ROOT] [--summary-file PATH]
  python advisoryrun.py --selftest
Exit codes: 0 always, except 2 for a usage error and 1 when the workflow-audit self-test fails.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import corpuscheck
except ImportError:
    corpuscheck = None

CHECKS = [
    ("definitions", ["python", "equalnet/tools/definitionscheck.py", "equalnet"]),
    ("dimension self-test", ["python", "equalnet/tools/dimensioncheck.py", "--selftest"]),
    ("corpus self-test", ["python", "equalnet/tools/corpuscheck.py", "--selftest"]),
]
TIMEOUT = 120
PINNED = re.compile(r"@[0-9a-f]{40}$")
READ_ONLY = ("read", "none")
CRASH = ("Traceback (most recent call last)", "stack traceback:")

GOOD = """name: t
on:
  pull_request:
permissions:
  contents: read
jobs:
  j:
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    steps:
      - name: s
        run: echo hello
"""
AUDIT_CASES = [
    ("pull_request_target", GOOD.replace("pull_request:", "pull_request_target:")),
    ("permissions_not_read_only", GOOD.replace("contents: read", "contents: write")),
    ("secrets_referenced", GOOD.replace("run: echo hello", "run: echo hello\n        env:\n          T: ${{ secrets.TOKEN }}")),
    ("action_not_pinned_to_sha", GOOD.replace("      - name: s\n", "      - uses: actions/checkout@v4\n      - name: s\n")),
    ("expression_in_run", GOOD.replace("echo hello", "echo ${{ github.head_ref }}")),
    ("network_download", GOOD.replace("echo hello", "curl https://example.org")),
    ("write_command", GOOD.replace("echo hello", "git push origin main")),
    ("unpinned_package", GOOD.replace("echo hello", "python3 -m pip install requests")),
    ("no_timeout", GOOD.replace("    timeout-minutes: 5\n", "")),
]


def auditworkflow(text: str) -> list:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return ["unreadable_yaml"]
    if not isinstance(doc, dict):
        return ["unreadable_yaml"]
    found = set()
    triggers = doc.get("on", doc.get(True))
    names = triggers if isinstance(triggers, (list, dict)) else [triggers]
    if "pull_request_target" in names:
        found.add("pull_request_target")

    def readonly(perms) -> bool:
        return isinstance(perms, dict) and all(v in READ_ONLY for v in perms.values())

    if not readonly(doc.get("permissions")):
        found.add("permissions_not_read_only")
    if "secrets." in text:
        found.add("secrets_referenced")
    for job in (doc.get("jobs") or {}).values():
        if not isinstance(job, dict):
            continue
        if "timeout-minutes" not in job:
            found.add("no_timeout")
        if "permissions" in job and not readonly(job["permissions"]):
            found.add("permissions_not_read_only")
        for step in job.get("steps") or []:
            if not isinstance(step, dict):
                continue
            if step.get("uses") and not PINNED.search(str(step["uses"])):
                found.add("action_not_pinned_to_sha")
            run = step.get("run")
            if not run:
                continue
            if "${{" in run:
                found.add("expression_in_run")
            if re.search(r"\b(curl|wget)\b", run):
                found.add("network_download")
            if re.search(r"\bgit\s+push\b|\bgh\s", run):
                found.add("write_command")
            for match in re.finditer(r"pip\s+install\s+([^\n]+)", run):
                for quoted, bare in re.findall(r"\"([^\"]+)\"|(\S+)", match.group(1)):
                    package = quoted or bare
                    if not package.startswith("-") and "==" not in package:
                        found.add("unpinned_package")
    return sorted(found)


def auditselftest() -> int:
    failed = 0
    clean = auditworkflow(GOOD)
    failed += bool(clean)
    print(("pass " if not clean else "FAIL ") + f"clean workflow has no findings {clean}")
    for code, text in AUDIT_CASES:
        got = auditworkflow(text)
        ok = code in got
        failed += not ok
        print(("pass " if ok else "FAIL ") + f"seeded {code}: findings {got}")
    print("problems", failed)
    return 1 if failed else 0


def execute(root: Path, argv: list) -> tuple:
    """Run one command. Returns (exit code or None, status, detail).

    Status is pass for exit 0, fail for exit 1, other for any further exit code, crashed when the output
    shows a traceback, and skipped or error when the command could not run.
    """
    program = argv[0]
    if program == "python":
        argv = [sys.executable] + argv[1:]
    elif shutil.which(program) is None:
        return None, "skipped", f"{program} is not installed"
    try:
        done = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as err:
        return None, "error", str(err)[:200]
    code = done.returncode
    if any(marker in done.stderr for marker in CRASH):
        lines = done.stderr.strip().splitlines()
        return code, "crashed", f"exit {code}; crashed with a traceback; last line: {lines[-1][:200] if lines else ''}"
    lines = done.stdout.strip().splitlines()
    tail = lines[-1][:200] if lines else ""
    status = "pass" if code == 0 else "fail" if code == 1 else "other"
    return code, status, f"exit {code}; last line: {tail}"


def runcommand(root: Path, argv: list) -> tuple:
    _, status, detail = execute(root, argv)
    return {"crashed": "error", "other": "error"}.get(status, status), detail


def lessonrows(root: Path) -> list:
    if corpuscheck is None:
        return [("corpus checks", "error", "corpuscheck.py could not be imported, so no lesson was run")]
    entries, rows = corpuscheck.inspect(root)
    for lesson, name, problems in entries:
        if problems:
            rows.append((name, "refused", "refused by the corpus checks: " + "; ".join(problems)))
            continue
        missing = [f for f in lesson["files"] if not (root / f).exists()]
        if missing:
            rows.append((name, "fail", f"missing files {missing}"))
            continue
        code, status, detail = execute(root, lesson["command"])
        if code is None or status == "crashed":
            rows.append((name, "error" if status == "crashed" else status, detail))
            continue
        want = lesson.get("expectedexit", 0 if lesson["expectedstatus"] == "pass" else 1)
        rows.append((name, "as expected" if code == want else "differs", f"expected exit {want}; {detail}"))
    return rows


def render(rows: list) -> str:
    lines = ["## Advisory checks", "", "These results are advisory. They block nothing and change nothing.", "", "| Item | Status | Detail |", "|---|---|---|"]
    lines += [f"| {name} | {status} | {detail.replace('|', '/')} |" for name, status, detail in rows]
    return "\n".join(lines) + "\n"


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only advisory checks.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--summary-file")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return auditselftest()
    root = Path(args.root)
    rows = [("check: " + name, *runcommand(root, command)) for name, command in CHECKS]
    for path in sorted((root / ".github" / "workflows").glob("*.yml")):
        findings = auditworkflow(path.read_text(encoding="utf-8"))
        rows.append(("workflow audit: " + path.name, "pass" if not findings else "fail", ", ".join(findings) or "no findings"))
    rows += lessonrows(root)
    text = render(rows)
    print(text)
    target = args.summary_file or os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
