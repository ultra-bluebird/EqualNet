import copy
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator


def extrachecks(finding):
    errors = []
    unc = finding.get("uncertainty", {})
    if unc.get("kind") == "interval" and unc["low"] > unc["high"]:
        errors.append("interval low exceeds high")
    return errors


def check(finding, validator):
    errors = [e.message for e in validator.iter_errors(finding)]
    if not errors:
        errors = extrachecks(finding)
    return errors


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    schema = yaml.safe_load((root / "schema" / "unresolvedfinding.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    findings = yaml.safe_load((root / "examples" / "unresolvedfindings.yaml").read_text(encoding="utf-8"))
    problems = 0
    for item in findings:
        errs = check(item, validator)
        problems += bool(errs)
        print(("FAIL " if errs else "pass ") + item["findingid"], errs)
    base = findings[1]
    negatives = []
    unknownfloor = copy.deepcopy(base)
    unknownfloor.update(affectsfloor="unknown", blocksacceptance=False)
    negatives.append(("unknown floor impact cannot be accepted", unknownfloor))
    reversed_interval = copy.deepcopy(base)
    reversed_interval["uncertainty"].update(low=0.9, high=0.1)
    negatives.append(("reversed interval rejected", reversed_interval))
    nodirection = copy.deepcopy(base)
    del nodirection["uncertainty"]["direction"]
    negatives.append(("interval without direction rejected", nodirection))
    badbeta = copy.deepcopy(findings[2])
    badbeta["uncertainty"]["alpha"] = 0
    negatives.append(("beta with zero alpha rejected", badbeta))
    ranked = copy.deepcopy(base)
    ranked["score"] = 1
    negatives.append(("ranking field rejected", ranked))
    noevidence = copy.deepcopy(base)
    noevidence["evidenceneeded"] = []
    negatives.append(("empty evidence list rejected", noevidence))
    for name, item in negatives:
        rejected = bool(check(item, validator))
        problems += not rejected
        print(("pass " if rejected else "FAIL ") + name)
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
