import copy
import json
import re
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

BLOCKED = {"total", "count", "score", "rank", "severity", "priority", "tier", "grade", "rating"}
BANNED = re.compile(r"\b(todo|tbd|fixme|stub)\b", re.I)
EXPECTED = set(range(1, 22))


def blocked(obj, path=""):
    hits = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in BLOCKED:
                hits.append(path + "/" + str(key))
            hits.extend(blocked(value, path + "/" + str(key)))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            hits.extend(blocked(value, path + "/" + str(i)))
    return hits


def check(validator, register):
    errs = [e.message for e in validator.iter_errors(register)]
    if errs:
        return errs
    errs.extend("blocked field " + h for h in blocked(register))
    ids = [e["limitid"] for e in register["entries"]]
    if len(set(ids)) != len(ids):
        errs.append("duplicate limitid")
    seen = []
    for entry in register["entries"]:
        seen.extend(entry["notes"])
        if entry["status"] == "implemented" and entry["evidencelabel"] == "unsupported":
            errs.append(entry["limitid"] + " implemented items need supporting evidence")
        if BANNED.search(entry["closingcheck"]) or BANNED.search(entry["statement"]):
            errs.append(entry["limitid"] + " contains placeholder wording")
    if len(set(seen)) != len(seen):
        errs.append("a note is covered more than once")
    missing = EXPECTED - set(seen)
    extra = set(seen) - EXPECTED
    if missing:
        errs.append("notes not covered: " + ", ".join(str(n) for n in sorted(missing)))
    if extra:
        errs.append("unknown notes: " + ", ".join(str(n) for n in sorted(extra)))
    return errs


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    schema = json.loads((root / "schema" / "limitationsregister.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    register = yaml.safe_load((root / "examples" / "limitationsregister.yaml").read_text(encoding="utf-8"))
    problems = 0
    errs = check(validator, register)
    problems += bool(errs)
    print(("FAIL " if errs else "pass ") + "register", errs)
    themes = {}
    for entry in register["entries"]:
        themes.setdefault(entry["theme"], []).append(entry["limitid"])
    for theme, ids in themes.items():
        print("  ", theme, ids)

    def mutate(name, fn):
        nonlocal problems
        copy_ = copy.deepcopy(register)
        fn(copy_)
        rejected = bool(check(validator, copy_))
        problems += not rejected
        print(("pass " if rejected else "FAIL ") + name)

    mutate("score field rejected", lambda r: r["entries"][0].update(score=3))
    mutate("top level total rejected", lambda r: r.update(total=21))
    mutate("missing closing check rejected", lambda r: r["entries"][0].pop("closingcheck"))
    mutate("placeholder wording rejected", lambda r: r["entries"][1].update(closingcheck="This is a TODO for later"))
    mutate("implemented without evidence rejected", lambda r: r["entries"][0].update(evidencelabel="unsupported"))
    mutate("dropped note rejected", lambda r: r["entries"].pop())
    mutate("duplicated note rejected", lambda r: r["entries"][1].update(notes=[1]))
    mutate("unknown theme rejected", lambda r: r["entries"][0].update(theme="misc"))
    mutate("descriptive flag removed rejected", lambda r: r.update(descriptiveonly=False))
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
