"""Advisory checker for the host decision record: shape, unresolved choices and tightening-only changes.

Design proposal. The record lists each open host choice with its options, a proposal, the evidence behind the proposal and what
is unknown. Nothing is decided here: a decision is the host's, recorded with a reviewer and a date, and until then the choice is
reported as unresolved and the record as blocked pending host review. A proposal is not a decision and silence is not consent.
Tightening only. Where a choice has a numeric direction (stricter is higher or lower), weakens(old, new) reports whether a
revision moves the other way, and a revision that weakens is refused. Direction is stated per choice, and a gain on one choice
never offsets a loss on another.

Usage:
  python decisioncheck.py [--record PATH] [--selftest]
Exit codes: 0 well formed, 1 malformed or a failed self-test, 2 a usage or input error.
"""
import argparse
import sys
from pathlib import Path

import yaml

LABELS = ("evidence", "assumption", "self-description", "design proposal", "project policy", "law")
DEFAULTRECORD = Path(__file__).resolve().parent.parent / "decisions" / "hostchoices.yaml"
MAXBYTES = 500_000


def text(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def validate(d) -> list:
    if not isinstance(d, dict):
        return ["a decision must be a mapping"]
    errors, label = [], d.get("id", "?")
    for field in ("id", "question", "options", "proposal", "evidence", "unknowns", "host_decision", "review", "withdrawal_effect", "tightening_only", "evidencelabel"):
        if field not in d:
            errors.append(f"{label}: missing {field}")
    if errors:
        return errors
    ids = [o.get("id") for o in d["options"]] if isinstance(d["options"], list) and all(isinstance(o, dict) for o in d["options"]) else None
    if not text(d["id"]) or not text(d["question"]) or not ids or len(set(ids)) != len(ids) or len(ids) < 2:
        errors.append(f"{label}: needs an id, a question and at least two distinct options")
        return errors
    if d["proposal"] not in ids:
        errors.append(f"{label}: the proposal is not one of the options")
    if d["host_decision"] is not None and d["host_decision"] not in ids:
        errors.append(f"{label}: the host decision is not one of the options")
    if not (isinstance(d["evidence"], list) and d["evidence"] and all(text(e) for e in d["evidence"])) or not (isinstance(d["unknowns"], list) and d["unknowns"]):
        errors.append(f"{label}: needs evidence and at least one unknown")
    review = d["review"]
    if not isinstance(review, dict) or not isinstance(review.get("host_reviewed"), bool):
        errors.append(f"{label}: review must record host_reviewed")
    elif review["host_reviewed"] and not (text(review.get("reviewer")) and text(str(review.get("date") or "")) and d["host_decision"]):
        errors.append(f"{label}: a recorded review needs a reviewer, a date and a decision")
    if d["host_decision"] is not None and not (isinstance(review, dict) and review.get("host_reviewed")):
        errors.append(f"{label}: a decision without a recorded review")
    if d["withdrawal_effect"] != "none" or d["tightening_only"] is not True or d["evidencelabel"] not in LABELS:
        errors.append(f"{label}: withdrawal must have no effect, changes must be tightening only, and the evidence label must be listed")
    if "stricter" in d:
        values = [o.get("value") for o in d["options"] if o.get("value") is not None]
        if d["stricter"] not in ("higher", "lower") or not values or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            errors.append(f"{label}: a direction needs numeric option values")
    return errors


def weakens(d: dict, old_id: str, new_id: str) -> bool:
    if "stricter" not in d:
        raise ValueError("this choice has no numeric direction")
    value = {o["id"]: o.get("value") for o in d["options"]}
    if value.get(old_id) is None or value.get(new_id) is None:
        raise ValueError("both options need numeric values")
    return value[new_id] < value[old_id] if d["stricter"] == "higher" else value[new_id] > value[old_id]


def load(path: Path) -> list:
    if path.stat().st_size > MAXBYTES:
        raise ValueError("the record is too large")
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("decisions"), list) or not doc["decisions"]:
        raise ValueError("the record needs a non-empty decisions list")
    return doc["decisions"]


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    decisions = load(DEFAULTRECORD)
    by = {d["id"]: d for d in decisions}
    expect("every decision in the record is well formed", all(validate(d) == [] for d in decisions))
    expect("every id is unique and carries no number from a work list", len(by) == len(decisions) and not any(ch.isdigit() for d in decisions for ch in d["id"]))
    expect("no choice is decided and none is reviewed", all(d["host_decision"] is None and d["review"]["host_reviewed"] is False for d in decisions))
    expect("every proposal is one of its options", all(d["proposal"] in [o["id"] for o in d["options"]] for d in decisions))
    expect("fewer witnesses, a looser tolerance and a lower opener count are weakening", weakens(by["witnesscount"], "thirteen", "seven") and weakens(by["attestationtolerance"], "tight", "loose") and weakens(by["openingcapacity"], "sixtyfour", "four"))
    expect("more witnesses and a tighter tolerance are not weakening", not weakens(by["witnesscount"], "seven", "twentytwo") and not weakens(by["attestationtolerance"], "loose", "tight"))
    expect("a wider blackout threshold and a longer margin are not weakening, and narrowing them is", not weakens(by["blackoutthreshold"], "two", "five") and weakens(by["blackoutthreshold"], "five", "two") and weakens(by["blackoutmargin"], "sixty", "thirty"))
    expect("a choice with no direction cannot be compared", all(_raises(c) for c in (lambda: weakens(by["attestationmethod"], "witnessquorum", "beaconanchored"), lambda: weakens(by["receiptallowance"], "keepsupplied", "quantilederived"))))
    base = dict(decisions[0])
    bad = [dict(base, proposal="nothing"), dict(base, host_decision="witnessquorum"), dict(base, host_decision="witnessquorum", review={"host_reviewed": True, "reviewer": None, "date": None}),
           dict(base, withdrawal_effect="loses help"), dict(base, tightening_only=False), dict(base, options=[base["options"][0]]), {k: v for k, v in base.items() if k != "unknowns"}, "text"]
    expect("malformed decisions are refused", all(validate(b) for b in bad))
    reviewed = dict(base, host_decision="witnessquorum", review={"host_reviewed": True, "reviewer": "the host", "date": "2026-12-14"})
    expect("a decision with a reviewer, a date and a listed option is accepted", validate(reviewed) == [])
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory host decision record checker.")
    parser.add_argument("--record", default=str(DEFAULTRECORD))
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        decisions = load(Path(args.record))
    except (OSError, ValueError, yaml.YAMLError) as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    bad = 0
    print("decision | proposal | host decision | state")
    for d in decisions:
        errors = validate(d)
        bad += len(errors)
        for e in errors:
            print("ERROR " + e)
        if not errors:
            print(f"{d['id']} | {d['proposal']} | {d['host_decision'] or 'none'} | " + ("decided" if d["host_decision"] else "unresolved, blocked pending host review"))
    unresolved = sum(1 for d in decisions if isinstance(d, dict) and d.get("host_decision") is None)
    print(f"{len(decisions)} decisions, {bad} errors, {unresolved} unresolved")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
