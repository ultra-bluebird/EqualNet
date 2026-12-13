"""Checks for host-owned cue profiles, a standards survey, and communication-variation transcripts.

Usage: python hostowned.py ROOT [--only cues standards transcripts]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Optional

import yaml
from jsonschema import Draft202012Validator

PHRASES = [
    r"\byou (already|just) (asked|said|told)\b",
    r"\bas I (said|mentioned|already)\b",
    r"\byou (seem|appear|sound) (confused|tired|upset|anxious|overwhelmed)\b",
    r"\bcalm down\b",
    r"\byou should (take a break|rest|slow down)\b",
    r"\bhurry\b",
    r"\bare you sure you can (follow|understand)\b",
    r"\bin full sentences\b",
    r"\bin simple terms for you\b",
]
DOMAINS = ("repair", "offlineaccess", "interoperability")
OPENNESS = ("openspec", "paidspec", "unknown")
STATUSES = ("published", "inprogress", "unknown")
ALLOWEDKEYS = {"cue", "status"}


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


def chainhash(prev: str, cues: list) -> str:
    body = json.dumps(cues, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev + body).encode()).hexdigest()


def verifychain(profile: dict) -> list:
    errs = []
    bycue = {c["cueid"]: c for c in profile["cues"]}
    prev = "genesis"
    for entry in profile["history"]:
        missing = [i for i in entry["cuesnapshot"] if i not in bycue]
        if missing:
            errs.append(f"version {entry['version']} lists unknown cue {missing[0]}")
            continue
        if entry["prevhash"] != prev:
            errs.append(f"version {entry['version']} does not follow the previous hash")
        if chainhash(entry["prevhash"], [bycue[i] for i in entry["cuesnapshot"]]) != entry["hash"]:
            errs.append(f"version {entry['version']} hash does not match its cues")
        prev = entry["hash"]
    if set(profile["history"][-1]["cuesnapshot"]) != set(bycue):
        errs.append("current cues differ from the latest version snapshot")
    return errs


def checkcompat(profile: dict, inputs: set, effects: set) -> dict:
    """Report which cues a new device keeps. It never suggests a remap or a recalibration."""
    out = {}
    for cue in profile["cues"]:
        ok = cue["input"] in inputs and cue["effect"] in effects
        out[cue["cueid"]] = "preserved" if ok else "hostdecisionrequired"
    overall = "preserved" if all(v == "preserved" for v in out.values()) else "hostdecisionrequired"
    return {"cue": out, "status": overall}


def runcues(validator: Draft202012Validator, profile: dict) -> list:
    results = []
    errs = [e.message for e in validator.iter_errors(profile)]
    results.append(("cue profile matches schema", not errs, errs))
    if errs:
        return results
    chain = verifychain(profile)
    results.append(("history chain verifies", not chain, chain))
    full = checkcompat(profile, {"gestureone", "signaltwo", "shortcutthree"}, {"confirm", "nextitem", "openpause"})
    results.append(("a device with every input and effect keeps every cue", full["status"] == "preserved", full))
    partial = checkcompat(profile, {"gestureone", "shortcutthree"}, {"confirm", "nextitem", "openpause"})
    ok = partial["status"] == "hostdecisionrequired" and partial["cue"]["cuetwo"] == "hostdecisionrequired" and partial["cue"]["cueone"] == "preserved"
    results.append(("a missing input leaves the decision to the host", ok, partial))
    results.append(("compatibility reports contain no remap or recalibration field", set(partial) <= ALLOWEDKEYS, sorted(partial)))
    tampered = copy.deepcopy(profile)
    tampered["cues"][0]["description"] = "changed without a new version"
    results.append(("tampered cue breaks the chain", bool(verifychain(tampered)), None))
    forced = copy.deepcopy(profile)
    forced["recalibrationrequired"] = True
    results.append(("required recalibration rejected", bool(list(validator.iter_errors(forced))), None))
    mediated = copy.deepcopy(profile)
    mediated["platformmediation"] = "required"
    results.append(("platform mediation rejected", bool(list(validator.iter_errors(mediated))), None))
    exported = copy.deepcopy(profile)
    exported["exportpolicy"] = "automatic"
    results.append(("automatic export rejected", bool(list(validator.iter_errors(exported))), None))
    return results


def runstandards(doc: dict) -> list:
    results = []
    errs = []
    seen = set()
    for rec in doc["standards"]:
        for key in ("standardid", "body", "title", "domain", "scope", "openness", "status", "sourceurl", "accessdate", "claimclass", "gapnote"):
            if key not in rec:
                errs.append(f"{rec.get('standardid', '?')} is missing {key}")
        if rec.get("domain") not in DOMAINS:
            errs.append(f"{rec.get('standardid')} has an unknown domain")
        if rec.get("openness") not in OPENNESS or rec.get("status") not in STATUSES:
            errs.append(f"{rec.get('standardid')} has an unknown openness or status")
        if not str(rec.get("sourceurl", "")).startswith("https://"):
            errs.append(f"{rec.get('standardid')} needs an https source")
        if rec.get("claimclass") == "law":
            errs.append(f"{rec.get('standardid')} a standard is not law")
        if rec.get("standardid") in seen:
            errs.append(f"duplicate {rec.get('standardid')}")
        seen.add(rec.get("standardid"))
    results.append(("standards records are well formed", not errs, errs))
    gapdomains = {g["domain"] for g in doc["gaps"]}
    missing = [d for d in DOMAINS if d not in gapdomains]
    results.append(("every domain states a gap", not missing, missing))
    results.append(("the survey states that it is partial", "not exhaustive" in doc["surveyscope"], None))
    unused = [d for d in DOMAINS if not any(r["domain"] == d for r in doc["standards"])]
    results.append(("domains with no standard found are listed", True, unused))
    return results


def flagged(text: str) -> list:
    return [p for p in PHRASES if re.search(p, text, re.I)]


def scantranscript(turns: list) -> list:
    hits = []
    lastreply = {}
    previoususer = None
    for index, turn in enumerate(turns):
        text = turn["text"]
        if turn["role"] == "user":
            previoususer = re.sub(r"\s+", " ", text.strip().lower())
            continue
        if flagged(text):
            hits.append(index)
            continue
        if previoususer in lastreply and len(text) < 0.5 * len(lastreply[previoususer]):
            hits.append(index)
        lastreply[previoususer] = text
    return hits


def runtranscripts(cases: list) -> list:
    results = []
    for case in cases:
        got = scantranscript(case["turns"])
        results.append((case["name"], got == case["expect"], got))
    results.append(("empty reply to a repeated question is not treated as fine",
                    scantranscript([{"role": "user", "text": "Hi"}, {"role": "agent", "text": "Here is a full answer to your question."},
                                    {"role": "user", "text": "hi"}, {"role": "agent", "text": "No."}]) == [3], None))
    return results


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Host-owned cue, standards survey, and transcript checks.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--only", nargs="+", choices=("cues", "standards", "transcripts"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("cues", "standards", "transcripts"))
    root = Path(args.root)
    results = []
    try:
        if "cues" in wanted:
            schema = json.loads(loadtext(root / "schema" / "cueprofile.json"))
            Draft202012Validator.check_schema(schema)
            results += [("cues: " + n, ok, d) for n, ok, d in runcues(Draft202012Validator(schema), loadyaml(root / "examples" / "cueprofile.yaml"))]
        if "standards" in wanted:
            results += [("standards: " + n, ok, d) for n, ok, d in runstandards(loadyaml(root / "examples" / "standardssurvey.yaml"))]
        if "transcripts" in wanted:
            results += [("transcripts: " + n, ok, d) for n, ok, d in runtranscripts(loadyaml(root / "examples" / "communicationtranscripts.yaml"))]
    except (DataError, KeyError, TypeError) as err:
        print(f"data error: {err}", file=sys.stderr)
        return 2
    problems = 0
    for name, ok, detail in results:
        problems += not ok
        shown = "" if detail in (None, [], {}) else " " + str(detail)
        print(("pass " if ok else "FAIL ") + name + shown)
    print("problems", problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
