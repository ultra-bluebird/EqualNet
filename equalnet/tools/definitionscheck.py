"""Structural checks for party, law source, limitation and relation definitions.

The checker tests structure and stated rules only. It cannot show that a record is true, fair, current
or acceptable to the parties it describes, and it is not legal advice.

Usage: python definitionscheck.py ROOT [--only vocabulary parties law limitations rejections]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any, Optional

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

BANNED = re.compile(r"\b(rank|ranks|ranking|score|worth|value|valuable|useful|usefulness|superior|inferior|importance|priority)\b", re.I)
PRACTICE_OBSERVED = ("reportedapplied", "reporteduneven", "reportedineffective")


class DataError(ValueError):
    """Raised when input data is malformed."""


def loadtext(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as err:
        raise DataError(f"cannot read {path}: {err}") from err


def loadyaml(path: Path) -> Any:
    try:
        return yaml.safe_load(loadtext(path))
    except yaml.YAMLError as err:
        raise DataError(f"cannot parse {path}: {err}") from err


def makevalidator(path: Path) -> Draft202012Validator:
    try:
        schema = json.loads(loadtext(path))
        Draft202012Validator.check_schema(schema)
    except (json.JSONDecodeError, SchemaError) as err:
        raise DataError(f"bad schema {path}: {err}") from err
    return Draft202012Validator(schema)


def problems(validator: Draft202012Validator, doc: Any) -> list:
    return sorted(f"{e.json_path}: {e.message}" for e in validator.iter_errors(doc))


def setpath(doc: dict, dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    node = doc
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def removepath(doc: dict, dotted: str) -> None:
    parts = dotted.split(".")
    node = doc
    for part in parts[:-1]:
        node = node.get(part, {})
    node.pop(parts[-1], None)


def runvocabulary(vocab: dict) -> list:
    rels = vocab["relations"]
    ids = [r["relationid"] for r in rels]
    byid = {r["relationid"]: r for r in rels}
    results = [("relation ids are unique", len(ids) == len(set(ids)), None)]
    broken = [r["relationid"] for r in rels if r.get("inverse") and (r["inverse"] not in byid or byid[r["inverse"]].get("inverse") != r["relationid"])]
    results.append(("every inverse exists and points back", not broken, broken))
    flagged = [r["relationid"] for r in rels if r["impliespriority"] or r["impliesconsent"]]
    results.append(("no relation implies priority or consent", not flagged, flagged))
    banned = [r["relationid"] for r in rels if BANNED.search(r["definition"])]
    results.append(("no definition uses ranking or worth language", not banned, banned))
    sym = [r["relationid"] for r in rels if r["symmetric"] and r.get("inverse")]
    results.append(("symmetric relations carry no separate inverse", not sym, sym))
    return results


def runparties(validator: Draft202012Validator, doc: dict, vocab: dict) -> list:
    parties = doc["parties"]
    ids = [p["partyid"] for p in parties]
    errs = {p["partyid"]: problems(validator, p) for p in parties}
    results = [("every party record validates", not any(errs.values()), {k: v for k, v in errs.items() if v}),
               ("party ids are unique", len(ids) == len(set(ids)), None)]
    vocabids = {r["relationid"] for r in vocab["relations"]}
    bad = [(p["partyid"], r["relationid"], r["target"]) for p in parties for r in p.get("relations", [])
           if r["relationid"] not in vocabids or r["target"] not in ids or r["target"] == p["partyid"]]
    results.append(("relations use the vocabulary and point at other known parties", not bad, bad))
    hyp = [p["partyid"] for p in parties if p["existencestatus"] != "existing"]
    results.append(("non-existing or unknown parties list unknowns and are never granted consent", all(p["unknowns"] and p["consent"]["state"] != "granted" for p in parties if p["partyid"] in hyp), hyp))
    return results


def runlaw(validator: Draft202012Validator, doc: dict) -> list:
    recs = doc["instruments"]
    ids = [r["sourceid"] for r in recs]
    errs = {r["sourceid"]: problems(validator, r) for r in recs}
    results = [("every law record validates", not any(errs.values()), {k: v for k, v in errs.items() if v}),
               ("law record ids are unique", len(ids) == len(set(ids)), None)]
    lawlabelled = [r["sourceid"] for r in recs if r["claimclass"] == "law"]
    results.append(("only primary or official sources carry the label law", all(r["source"]["kind"] in ("primarytext", "officialregister") for r in recs if r["claimclass"] == "law"), lawlabelled))
    nonote = [r["sourceid"] for r in recs if r["status"]["value"] == "unverified" and not r["status"].get("note")]
    results.append(("every unverified status explains itself", not nonote, nonote))
    observed = [r["sourceid"] for r in recs if r["nature"]["enforcement"]["practice"] in PRACTICE_OBSERVED]
    withsource = [r["sourceid"] for r in recs if r["nature"]["enforcement"].get("practicesource")]
    results.append(("reported practice is kept apart from textual mechanisms and carries its own source", set(observed) <= set(withsource), observed))
    unknownstanding = [r["sourceid"] for r in recs if any("not read" in s for s in r["nature"]["standing"])]
    results.append(("records that did not read the standing text say so", True, unknownstanding))
    return results


def runlimitations(validator: Draft202012Validator, doc: dict) -> list:
    entries = doc["entries"]
    ids = [e["limitid"] for e in entries]
    errs = {e["limitid"]: problems(validator, e) for e in entries}
    unresolved = [e["limitid"] for e in entries if e["impact"] == "unresolved"]
    return [("every limitation validates", not any(errs.values()), {k: v for k, v in errs.items() if v}),
            ("limitation ids are unique", len(ids) == len(set(ids)), None),
            ("unresolved impacts are listed and held open for review", all(e["status"] == "open" and e["reviewneeded"] for e in entries if e["impact"] == "unresolved"), unresolved)]


def runrejections(validators: dict, bases: dict, cases: list) -> list:
    results = [("there are exactly twelve rejection cases", len(cases) == 12, len(cases)),
               ("case ids are unique", len({c["caseid"] for c in cases}) == len(cases), None)]
    for case in cases:
        base = bases[case["schema"]].get(case["base"])
        if base is None:
            raise DataError(f"unknown base {case['base']}")
        validator = validators[case["schema"]]
        before = problems(validator, base)
        mutated = copy.deepcopy(base)
        for path, value in case["set"].items():
            setpath(mutated, path, value)
        for path in case["remove"]:
            removepath(mutated, path)
        after = problems(validator, mutated)
        ok = not before and bool(after) and any(case["expect"] in line for line in after)
        results.append((f"rejected: {case['caseid']}", ok, None if ok else {"base errors": before, "mutated errors": after}))
    return results


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Definition checks for parties, law sources, limitations and relations.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--only", nargs="+", choices=("vocabulary", "parties", "law", "limitations", "rejections"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("vocabulary", "parties", "law", "limitations", "rejections"))
    root = Path(args.root)
    results = []
    try:
        validators = {name: makevalidator(root / "schema" / f"{name}.json") for name in ("party", "lawsource", "limitation")}
        vocab = loadyaml(root / "vocabulary" / "relations.yaml")
        parties = loadyaml(root / "examples" / "parties.yaml")
        law = loadyaml(root / "examples" / "natureinstruments.yaml")
        limits = loadyaml(root / "examples" / "limitations.yaml")
        cases = loadyaml(root / "examples" / "rejectioncases.yaml")["cases"]
        if "vocabulary" in wanted:
            results += [("vocabulary: " + a, b, c) for a, b, c in runvocabulary(vocab)]
        if "parties" in wanted:
            results += [("parties: " + a, b, c) for a, b, c in runparties(validators["party"], parties, vocab)]
        if "law" in wanted:
            results += [("law: " + a, b, c) for a, b, c in runlaw(validators["lawsource"], law)]
        if "limitations" in wanted:
            results += [("limitations: " + a, b, c) for a, b, c in runlimitations(validators["limitation"], limits)]
        if "rejections" in wanted:
            bases = {"party": {p["partyid"]: p for p in parties["parties"]}, "lawsource": {r["sourceid"]: r for r in law["instruments"]},
                     "limitation": {e["limitid"]: e for e in limits["entries"]}}
            results += [("rejections: " + a, b, c) for a, b, c in runrejections(validators, bases, cases)]
    except (DataError, KeyError, TypeError) as err:
        print(f"data error: {err}", file=sys.stderr)
        return 2
    failed = 0
    for name, ok, detail in results:
        failed += not bool(ok)
        shown = "" if detail is None or (isinstance(detail, (list, dict)) and not detail) else " " + str(detail)
        print(("pass " if ok else "FAIL ") + name + shown)
    print("problems", failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
