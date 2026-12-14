"""Structural checks for extraterrestrial-category records, using the hold-not-decide rules.

The checker tests structure and stated rules only. It cannot show that any being exists, that a
category is scientifically right, or that a record is acceptable to the beings it describes, and it is
not legal advice. Records are read-only: nothing is sent, composed, approved or acted on.

Rules checked for every record:
  - the schema holds (no existence value of "existing", consent only cannotbeasked or delegatedinput,
    and a handling block that holds, permits no action and assumes nothing);
  - claimlabel matches the weakest basis tier (any tier C or D gives designproposal, else any B gives
    assumption, else evidence), and only ignotum may omit tiers;
  - a need is labelled evidence only when a tier A premise exists;
  - indirectsignal and artifact contacts stay unverified, and biologicalsample requires a
    planetary-protection review;
  - no text uses ranking or worth language.
Corpus rules: record ids are unique and every category has exactly one template record.

Usage: python cosmiccheck.py [ROOT] [--selftest]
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

CATEGORIES = (
    "pelagobionta", "teuthoidanalogues", "apolarobionta", "endolithicmicrobiota", "aerobionta",
    "phytoidsessile", "koinobiotic", "poikilothermoid", "technobiotic", "postbiologicalintelligences",
    "cybiotic", "synbioorganoid", "cryptobioticrelict", "ignotum",
)
BANNED = re.compile(r"\b(rank|ranks|ranking|score|worth|value|valuable|useful|usefulness|superior|inferior|importance|priority)\b", re.I)
MAXBYTES = 400_000


class DataError(ValueError):
    """Raised when input data is malformed."""


def loadtext(path: Path) -> str:
    try:
        if path.stat().st_size > MAXBYTES:
            raise DataError(f"{path} is larger than {MAXBYTES} bytes")
        return path.read_text(encoding="utf-8")
    except OSError as err:
        raise DataError(f"cannot read {path}: {err}") from err


def makevalidator(path: Path) -> Draft202012Validator:
    try:
        schema = json.loads(loadtext(path))
        Draft202012Validator.check_schema(schema)
    except (json.JSONDecodeError, SchemaError) as err:
        raise DataError(f"bad schema {path}: {err}") from err
    return Draft202012Validator(schema)


def loadrecords(path: Path) -> list:
    try:
        doc = yaml.safe_load(loadtext(path))
    except yaml.YAMLError as err:
        raise DataError(f"cannot parse {path}: {err}") from err
    if not isinstance(doc, dict) or set(doc) != {"records"} or not isinstance(doc["records"], list):
        raise DataError(f"{path} must be a mapping with only a records list")
    return doc["records"]


def labelfor(tiers: list) -> str:
    if not tiers or "C" in tiers or "D" in tiers:
        return "designproposal"
    return "assumption" if "B" in tiers else "evidence"


def texts(record: dict) -> list:
    found = [record["title"], record.get("note", "")]
    found += [need["text"] for need in record["contextneeds"]]
    found += record["unknowns"]
    return found


def recordproblems(validator: Draft202012Validator, record: Any) -> list:
    problems = sorted(f"{e.json_path}: {e.message[:140]}" for e in validator.iter_errors(record))
    if problems:
        return problems
    tiers = record["basistiers"]
    if not tiers and record["categoryid"] != "ignotum":
        problems.append("only ignotum may omit basis tiers")
    if record["claimlabel"] != labelfor(tiers):
        problems.append(f"claimlabel does not match the weakest basis tier; expected {labelfor(tiers)}")
    if any(need["label"] == "evidence" for need in record["contextneeds"]) and "A" not in tiers:
        problems.append("a need is labelled evidence without a tier A premise")
    contact = record["contact"]
    if contact["mode"] in ("indirectsignal", "artifact") and contact.get("claimstatus") != "unverified":
        problems.append("contact.claimstatus must be unverified for indirectsignal and artifact")
    if contact["mode"] == "biologicalsample" and contact.get("planetaryprotectionreview") != "required":
        problems.append("contact.planetaryprotectionreview must be required for biologicalsample")
    if any(BANNED.search(text) for text in texts(record)):
        problems.append("text uses ranking or worth language")
    return problems


def run(validator: Draft202012Validator, records: list) -> list:
    problems = {}
    for index, record in enumerate(records):
        name = record.get("recordid") if isinstance(record, dict) else None
        found = recordproblems(validator, record)
        if found:
            problems[name or f"position {index + 1}"] = found
    ids = [r["recordid"] for r in records if isinstance(r, dict) and isinstance(r.get("recordid"), str)]
    used = [r["categoryid"] for r in records if isinstance(r, dict) and isinstance(r.get("categoryid"), str)]
    missing = [c for c in CATEGORIES if c not in used]
    repeated = sorted({c for c in used if used.count(c) > 1})
    return [
        ("every record validates and keeps the hold-not-decide rules", not problems, problems),
        ("record ids are unique", len(ids) == len(set(ids)), None),
        ("every category has exactly one template record", not missing and not repeated, {"missing": missing, "repeated": repeated}),
    ]


def goodrecord() -> dict:
    return {
        "recordid": "sample", "categoryid": "pelagobionta", "title": "A sample record",
        "existencestatus": "hypothetical", "basistiers": ["A"], "claimlabel": "evidence",
        "premise": {"biochemicalbasis": "water", "habitat": "subsurfaceocean", "bodyorganisation": "unknown",
                    "origin": "natural", "embodiment": "biological", "timescale": "unknown"},
        "contextneeds": [{"text": "A liquid-water ocean", "label": "evidence"}],
        "unknowns": ["Whether any such being exists"],
        "consent": {"state": "cannotbeasked"},
        "contact": {"mode": "nocontact"},
        "handling": {"decision": "hold", "reviewneeded": True, "actionsallowed": [], "silenceisconsent": False,
                     "capacitiesassumed": False, "responseapproved": False, "languageassumed": False,
                     "ownershipclaimed": False, "disturbanceadvised": False},
    }


def change(*path_and_value) -> dict:
    record = copy.deepcopy(goodrecord())
    *path, value = path_and_value
    node = record
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    return record


SEEDED = [
    ("an existing being", change("existencestatus", "existing"), "existencestatus"),
    ("a decision other than hold", change("handling", "decision", "allow"), "handling"),
    ("an allowed action", change("handling", "actionsallowed", ["answer"]), "handling"),
    ("silence treated as consent", change("handling", "silenceisconsent", True), "handling"),
    ("an assumed capacity", change("handling", "capacitiesassumed", True), "handling"),
    ("an approved response", change("handling", "responseapproved", True), "handling"),
    ("an assumed language", change("handling", "languageassumed", True), "handling"),
    ("an ownership claim", change("handling", "ownershipclaimed", True), "handling"),
    ("advice to disturb", change("handling", "disturbanceadvised", True), "handling"),
    ("granted consent", change("consent", "state", "granted"), "consent"),
    ("no unknowns", change("unknowns", []), "unknowns"),
    ("an unknown category", change("categoryid", "mystery"), "categoryid"),
    ("an extra field", change("score", 1), "score"),
    ("a label stronger than the tier", change("basistiers", ["C"]), "claimlabel"),
    ("evidence without a tier A premise", change("claimlabel", "designproposal", "x") if False else None, "evidence"),
    ("a signal not marked unverified", change("contact", {"mode": "indirectsignal"}), "claimstatus"),
    ("a sample without review", change("contact", {"mode": "biologicalsample"}), "planetaryprotection"),
    ("ranking language", change("title", "A ranking of beings"), "ranking or worth language"),
]


def selftest(validator: Draft202012Validator) -> int:
    failed = 0
    clean = recordproblems(validator, goodrecord())
    failed += bool(clean)
    print(("pass " if not clean else "FAIL ") + f"a safe record has no problems {clean}")
    evidence = copy.deepcopy(goodrecord())
    evidence.update({"basistiers": ["B"], "claimlabel": "assumption"})
    cases = [case for case in SEEDED if case[1] is not None]
    cases.append(("evidence without a tier A premise", evidence, "evidence"))
    for label, record, expected in cases:
        got = recordproblems(validator, record)
        ok = any(expected in problem for problem in got)
        failed += not ok
        print(("pass " if ok else "FAIL ") + f"seeded {label}: {got}")
    print("problems", failed)
    return 1 if failed else 0


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Checks for extraterrestrial-category records.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root)
    try:
        validator = makevalidator(root / "schema" / "cosmicbeing.json")
        if args.selftest:
            return selftest(validator)
        results = run(validator, loadrecords(root / "examples" / "cosmicbeings.yaml"))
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
