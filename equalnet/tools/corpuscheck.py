"""Teaching-corpus checks: structure, duplicate ids, safe paths, exit codes and a command allowlist.

Read-only. It reads the corpus and the schema, runs nothing, and takes no external action.
A lesson that fails any check is reported as refused and is not run by the advisory runner.
The allowlist permits only two kinds of command:
  python equalnet/tools/<name>.py [arguments]   (never advisoryrun.py itself)
  lua equalnet/tests/<name>.lua                 (no arguments)
Arguments may use only letters, digits and the characters _ . / = : , * ( ) + ^ space and -, and may
not start with a slash or contain a parent-directory segment.
Lesson files must be relative paths inside the equalnet folder.
Each lesson states expectedstatus (pass or fail). It may also state expectedexit (0, 1 or 2), the exact
exit code required. Without it, pass means exit 0 and fail means exit 1, so exit 2 (malformed input)
never counts as an expected failure. A stated expectedexit must agree with expectedstatus.
The schema check needs the jsonschema package and is reported as skipped when it is absent;
every other check uses only the standard library and PyYAML.

Usage:
  python corpuscheck.py [ROOT]
  python corpuscheck.py --selftest
Exit codes: 0 when no lesson is refused, 1 when a lesson is refused or the self-test fails,
2 for a usage error.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import yaml

try:
    import jsonschema
except ImportError:
    jsonschema = None

CORPUS = Path("equalnet/examples/teachingcorpus.yaml")
SCHEMA = Path("equalnet/schema/teachingcorpus.json")
HOME = "equalnet/"
MAXLESSONS = 50
MAXBYTES = 200_000
ID = re.compile(r"^[a-z]{3,40}$")
ARG = re.compile(r"^[A-Za-z0-9_./=:,*()+^ -]{1,120}$")
PATH = re.compile(r"^[A-Za-z0-9_./-]{1,120}$")
TOOL = re.compile(r"^equalnet/tools/[a-z]+\.py$")
TEST = re.compile(r"^equalnet/tests/[a-z]+\.lua$")
BLOCKED = {"equalnet/tools/advisoryrun.py"}
STATUSES = ("pass", "fail")
EXITS = (0, 1, 2)
LABELS = ("evidence", "assumption", "selfdescription", "designproposal", "projectpolicy", "law")
REQUIRED = ("lessonid", "title", "goal", "files", "command", "expectedstatus")
OPTIONAL = ("expectedexit", "claimlabel", "limits", "plainsummary")


def safepath(root: Path, rel) -> bool:
    if not isinstance(rel, str) or not PATH.match(rel) or rel.startswith("/") or ".." in rel.split("/"):
        return False
    base = root.resolve()
    try:
        return (base / rel).resolve().is_relative_to(base)
    except (OSError, RuntimeError):
        return False


def commandproblems(root: Path, command) -> list:
    if not isinstance(command, list) or not command or not all(isinstance(p, str) for p in command):
        return ["command must be a non-empty list of text"]
    if len(command) > 12:
        return ["command has too many parts"]
    program, args = command[0], command[1:]
    if program not in ("python", "lua"):
        return [f"program {program!r} is not allowed; only python and lua are"]
    if not args:
        return ["command names no script"]
    problems = []
    script = args[0]
    pattern = TOOL if program == "python" else TEST
    if not pattern.match(script):
        problems.append(f"script {script!r} is not an allowed path for {program}")
    elif script in BLOCKED:
        problems.append(f"script {script!r} may not be run from the corpus")
    elif not safepath(root, script):
        problems.append(f"script {script!r} is not a safe relative path")
    for argument in args[1:]:
        if not ARG.match(argument):
            problems.append(f"argument {argument!r} has characters outside the allowed set")
        elif argument.startswith("/") or ".." in argument.split("/"):
            problems.append(f"argument {argument!r} points outside the repository")
    if program == "lua" and len(args) != 1:
        problems.append("lua tests take no arguments")
    return problems


def textproblem(lesson: dict, key: str, low: int, high: int):
    value = lesson.get(key)
    if not isinstance(value, str) or not low <= len(value.strip()) <= high:
        return f"{key} must be text of {low} to {high} characters"
    return None


def exitproblem(lesson: dict):
    code = lesson["expectedexit"]
    if isinstance(code, bool) or not isinstance(code, int) or code not in EXITS:
        return "expectedexit must be 0, 1 or 2"
    status = lesson.get("expectedstatus")
    if status == "pass" and code != 0:
        return "expectedexit must be 0 when expectedstatus is pass"
    if status == "fail" and code == 0:
        return "expectedexit must be 1 or 2 when expectedstatus is fail"
    return None


def inspectlessons(root: Path, lessons: list) -> list:
    seen = set()
    out = []
    for position, lesson in enumerate(lessons, start=1):
        if not isinstance(lesson, dict):
            out.append((None, f"lesson: position {position}", ["lesson must be a mapping"]))
            continue
        lessonid = lesson.get("lessonid")
        valid = isinstance(lessonid, str) and bool(ID.match(lessonid))
        name = "lesson: " + (lessonid if valid else f"position {position}")
        problems = []
        missing = [f for f in REQUIRED if f not in lesson]
        if missing:
            problems.append(f"missing fields {missing}")
        unknown = sorted(str(k) for k in lesson if k not in REQUIRED + OPTIONAL)
        if unknown:
            problems.append(f"unknown field {unknown}")
        if "lessonid" in lesson:
            if not valid:
                problems.append("lessonid must be 3 to 40 lowercase letters")
            elif lessonid in seen:
                problems.append("duplicate lessonid")
            else:
                seen.add(lessonid)
        for key, low, high in (("title", 1, 200), ("goal", 1, 300)):
            if key in lesson:
                problems.append(textproblem(lesson, key, low, high))
        for key in ("limits", "plainsummary"):
            if key in lesson:
                problems.append(textproblem(lesson, key, 1, 300))
        if "files" in lesson:
            files = lesson["files"]
            if not isinstance(files, list) or len(files) > 10:
                problems.append("files must be a list of at most 10 paths")
            else:
                for rel in files:
                    if not safepath(root, rel) or not rel.startswith(HOME):
                        problems.append(f"file path {rel!r} is not a safe relative path inside {HOME}")
        if "command" in lesson:
            problems += commandproblems(root, lesson["command"])
        if "expectedstatus" in lesson and lesson["expectedstatus"] not in STATUSES:
            problems.append("expectedstatus must be pass or fail")
        if "expectedexit" in lesson:
            problems.append(exitproblem(lesson))
        if "claimlabel" in lesson and lesson["claimlabel"] not in LABELS:
            problems.append("claimlabel is not one of the project labels")
        out.append((lesson, name, [p for p in problems if p]))
    return out


def schemarows(root: Path, doc) -> list:
    if jsonschema is None:
        return [("corpus: schema", "skipped", "jsonschema is not installed")]
    try:
        schema = json.loads((root / SCHEMA).read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        validator.check_schema(schema)
    except (OSError, ValueError, jsonschema.exceptions.SchemaError) as err:
        return [("corpus: schema", "error", f"cannot use the schema: {str(err)[:200]}")]
    errors = sorted(validator.iter_errors(doc), key=lambda e: [str(p) for p in e.absolute_path])
    if not errors:
        return [("corpus: schema", "pass", "the corpus matches the schema")]
    detail = "; ".join("/".join(str(p) for p in e.absolute_path) + ": " + e.message[:80] for e in errors[:5])
    return [("corpus: schema", "fail", detail[:400])]


def inspect(root: Path) -> tuple:
    path = root / CORPUS
    try:
        if path.stat().st_size > MAXBYTES:
            return [], [("corpus: structure", "fail", f"the corpus is larger than {MAXBYTES} bytes")]
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError) as err:
        return [], [("corpus: structure", "error", f"cannot read the teaching corpus: {err}")]
    if not isinstance(doc, dict) or set(doc) != {"lessons"} or not isinstance(doc["lessons"], list):
        return [], [("corpus: structure", "fail", "expected a mapping with only a lessons list")]
    if len(doc["lessons"]) > MAXLESSONS:
        return [], [("corpus: structure", "fail", f"more than {MAXLESSONS} lessons")]
    rows = schemarows(root, doc)
    entries = inspectlessons(root, doc["lessons"])
    refused = sum(1 for _, _, problems in entries if problems)
    rows.append(("corpus: structure", "fail" if refused else "pass",
                 f"{len(entries)} lessons checked, {refused} refused"))
    return entries, rows


def goodlesson() -> dict:
    return {
        "lessonid": "sample", "title": "A sample", "goal": "Show one safe lesson",
        "files": ["equalnet/examples/parties.yaml"],
        "command": ["python", "equalnet/tools/definitionscheck.py", "equalnet", "--only", "parties"],
        "expectedstatus": "pass",
    }


BENCH = ["python", "equalnet/tools/dimensioncheck.py", "--benchmark", "--corpus"]
CASES = [
    ("program not allowed", {"command": ["bash", "equalnet/tools/definitionscheck.py"]}, "not allowed"),
    ("inline python", {"command": ["python", "-c", "print(1)"]}, "script"),
    ("runner calling itself", {"command": ["python", "equalnet/tools/advisoryrun.py", "."]}, "may not be run"),
    ("script outside tools", {"command": ["python", "equalnet/examples/parties.yaml"]}, "script"),
    ("traversal in script", {"command": ["python", "equalnet/tools/../../x.py"]}, "script"),
    ("odd argument characters", {"command": ["python", "equalnet/tools/dimensioncheck.py", "$(id)"]}, "outside the allowed set"),
    ("absolute path argument", {"command": BENCH + ["/etc/passwd"]}, "outside the repository"),
    ("parent path argument", {"command": BENCH + ["../x.yaml"]}, "outside the repository"),
    ("lua with arguments", {"command": ["lua", "equalnet/tests/policysandboxtests.lua", "x"]}, "no arguments"),
    ("traversal in file path", {"files": ["../secret"]}, "file path"),
    ("absolute file path", {"files": ["/etc/passwd"]}, "file path"),
    ("file outside the equalnet folder", {"files": ["README.md"]}, "file path"),
    ("unknown field", {"score": 1}, "unknown field"),
    ("bad status", {"expectedstatus": "maybe"}, "expectedstatus"),
    ("bad id", {"lessonid": "Bad_Id"}, "lessonid"),
    ("bad label", {"claimlabel": "worth"}, "claimlabel"),
    ("exit code out of range", {"expectedexit": 3}, "expectedexit"),
    ("exit code contradicts pass", {"expectedexit": 1}, "expectedexit"),
    ("exit code contradicts fail", {"expectedstatus": "fail", "expectedexit": 0}, "expectedexit"),
]


def selftest() -> int:
    root = Path(".")
    failed = 0
    clean = inspectlessons(root, [goodlesson()])[0][2]
    failed += bool(clean)
    print(("pass " if not clean else "FAIL ") + f"a safe lesson has no problems {clean}")
    stated = inspectlessons(root, [{**goodlesson(), "expectedstatus": "fail", "expectedexit": 2}])[0][2]
    failed += bool(stated)
    print(("pass " if not stated else "FAIL ") + f"a fail lesson may state exit 2 {stated}")
    for label, change, expected in CASES:
        lesson = {**goodlesson(), **change}
        got = inspectlessons(root, [lesson])[0][2]
        ok = any(expected in problem for problem in got)
        failed += not ok
        print(("pass " if ok else "FAIL ") + f"seeded {label}: {got}")
    twice = inspectlessons(root, [goodlesson(), goodlesson()])[1][2]
    ok = any("duplicate" in problem for problem in twice)
    failed += not ok
    print(("pass " if ok else "FAIL ") + f"seeded duplicate lessonid: {twice}")
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Read-only teaching-corpus checks.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    entries, rows = inspect(Path(args.root))
    for name, status, detail in rows:
        print(f"{status} {name}: {detail}")
    refused = 0
    for _, name, problems in entries:
        if problems:
            refused += 1
            print(f"refused {name}: " + "; ".join(problems))
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
