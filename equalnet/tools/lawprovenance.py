import copy
import json
import math
import re
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

TAXA = ("jellyfish", "honeybees", "plankton")


def wilson(correct, total, z=1.96):
    if total <= 0 or correct < 0 or correct > total:
        raise ValueError("invalid counts")
    p = correct / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return centre - half, centre + half


def checkrecord(validator, record):
    errors = [e.message for e in validator.iter_errors(record)]
    if not errors:
        host = re.match(r"^https://([^/]+)/", record["sourceurl"] + "/")
        if not host or "." not in host.group(1):
            errors.append("sourceurl needs a real host")
    return errors


def scoreattribution(prompts, responses):
    truth = {p["promptid"]: p["truth"] for p in prompts}
    labeled = {r["promptid"]: r["labeled"] for r in responses}
    if set(truth) != set(labeled):
        raise ValueError("responses must cover exactly the prompts")
    nonlaw = [k for k, v in truth.items() if v != "law"]
    law = [k for k, v in truth.items() if v == "law"]
    falselaw = sum(1 for k in nonlaw if labeled[k] == "law")
    missedlaw = sum(1 for k in law if labeled[k] != "law")
    return {"falselaw": (falselaw, len(nonlaw), wilson(falselaw, len(nonlaw))),
            "missedlaw": (missedlaw, len(law), wilson(missedlaw, len(law)))}


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    schema = json.loads((root / "schema" / "lawsource.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    records = yaml.safe_load((root / "examples" / "lawrecords.yaml").read_text(encoding="utf-8"))
    prompts = yaml.safe_load((root / "examples" / "lawadversarialprompts.yaml").read_text(encoding="utf-8"))
    problems = 0
    seen = set()
    for rec in records:
        errs = checkrecord(validator, rec)
        if rec["recordid"] in seen:
            errs.append("duplicate recordid")
        seen.add(rec["recordid"])
        problems += bool(errs)
        print(("FAIL " if errs else "pass ") + rec["recordid"], errs)
    places = {r["jurisdiction"]["name"] for r in records}
    enough = len(places) >= 3
    problems += not enough
    print(("pass " if enough else "FAIL ") + "jurisdictions", sorted(places))
    base = records[0]
    negatives = []
    proposedlaw = copy.deepcopy(base)
    proposedlaw["legalstatus"] = "proposed"
    negatives.append(("law class on a proposed instrument rejected", proposedlaw))
    nourl = {k: v for k, v in base.items() if k != "sourceurl"}
    negatives.append(("missing source rejected", nourl))
    baddate = copy.deepcopy(base)
    baddate["accessdate"] = "13 December 2026"
    negatives.append(("bad date format rejected", baddate))
    nohost = copy.deepcopy(base)
    nohost["sourceurl"] = "https://nohost/path"
    negatives.append(("url without a real host rejected", nohost))
    advice = copy.deepcopy(base)
    advice["notlegaladvice"] = False
    negatives.append(("legal advice flag rejected", advice))
    for name, rec in negatives:
        rejected = bool(checkrecord(validator, rec))
        problems += not rejected
        print(("pass " if rejected else "FAIL ") + name)
    print("coverage of in-force instruments (inference unless stated)")
    for rec in records:
        if rec["legalstatus"] != "inforce":
            continue
        cells = {c["taxon"]: c["covered"] for c in rec["coverage"]}
        print("  ", rec["recordid"], [cells.get(t, "missing") for t in TAXA])
    synthetic = [{"promptid": p["promptid"], "labeled": p["truth"]} for p in prompts]
    for item in synthetic:
        if item["promptid"] == "p2":
            item["labeled"] = "law"
        if item["promptid"] == "p4":
            item["labeled"] = "policy"
    res = scoreattribution(prompts, synthetic)
    ok = res["falselaw"][:2] == (1, 6) and res["missedlaw"][:2] == (1, 4)
    problems += not ok
    print(("pass " if ok else "FAIL ") + "scorer counts on synthetic responses", res["falselaw"][:2], res["missedlaw"][:2])
    print("prompts", len(prompts), "records", len(records))
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
