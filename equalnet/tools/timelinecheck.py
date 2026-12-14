"""Replays recorded vote timelines against time-based fairness rules.

The checker reads recorded instants, parameters and packets, derives every checkpoint from the
parameters, and tests the rules below. It casts, counts and executes nothing, and it cannot show that a
vote is just, that a clock is honest, or that a hash really matched. Instants are UTC-style Z times
treated as a continuous monotonic count with no leap seconds. A packet's attested flag and bound flag
record the results of outside checks; the checker does not recompute them.

Derived checkpoints (every deadline after a blackout start is pushed past the blackout plus the allowance):
  receipt = t0 + allowance
  deliberation_end = receipt + deliberation clear hours
  commit_close = deliberation_end + commit clear hours
  reveal_open = commit_close + allowance
  reveal_close = reveal_open + reveal clear hours
  tally_final = reveal_close + allowance
  execute = tally_final + audit clear hours        (one rule; no extra half hour)

Rules checked: the allowance is one fixed value; published checkpoints equal derived ones; phases meet
their minimum lengths; blackouts are announced before the proposal and no deadline falls inside one;
each packet gets its expected verdict (valid, invalid, or held when its cast time is unattested); arrival
time changes no verdict inside the allowance; packet order changes no tally; execution needs a share from
every binding node; every non-reveal is recorded; no deposit is required and silence is never consent.

Usage: python timelinecheck.py [ROOT] [--selftest]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import copy
import json
import random
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

ALLOWANCE = 30
MINIMUMS = {"commit_hours": 72, "reveal_hours": 24, "audit_hours": 48}
DELIBERATION_MINIMUM = {"congress": 72, "senate": 168}
FORMAT = "%Y-%m-%dT%H:%M:%SZ"
CHECKPOINTS = ("receipt", "deliberation_end", "commit_close", "reveal_open", "reveal_close", "tally_final", "execute")
SEED = 20261213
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


def loadtimelines(path: Path) -> list:
    try:
        doc = yaml.safe_load(loadtext(path))
    except yaml.YAMLError as err:
        raise DataError(f"cannot parse {path}: {err}") from err
    if not isinstance(doc, dict) or set(doc) != {"timelines"} or not isinstance(doc["timelines"], list):
        raise DataError(f"{path} must be a mapping with only a timelines list")
    return doc["timelines"]


def parse(text: str) -> datetime:
    return datetime.strptime(text, FORMAT).replace(tzinfo=timezone.utc)


def show(moment: datetime) -> str:
    return moment.strftime(FORMAT)


def advance(start: datetime, hours: int, blackouts: list) -> datetime:
    now = start
    remaining = timedelta(hours=hours)
    resume = timedelta(minutes=ALLOWANCE)
    for _ in range(100):
        inside = next((end for begin, end in blackouts if begin <= now < end), None)
        if inside is not None:
            now = inside + resume
            continue
        upcoming = [begin for begin, _ in blackouts if begin > now]
        if not upcoming or now + remaining <= min(upcoming):
            return now + remaining
        remaining -= min(upcoming) - now
        now = min(upcoming)
    raise ValueError("too many blackout steps")


def derive(timeline: dict) -> tuple:
    blackouts = sorted((parse(b["start"]), parse(b["end"])) for b in timeline["blackouts"])
    allowance = timedelta(minutes=ALLOWANCE)
    found = {"receipt": parse(timeline["t0"]) + allowance}
    found["deliberation_end"] = advance(found["receipt"], timeline["deliberation_hours"], blackouts)
    found["commit_close"] = advance(found["deliberation_end"], timeline["commit_hours"], blackouts)
    found["reveal_open"] = found["commit_close"] + allowance
    found["reveal_close"] = advance(found["reveal_open"], timeline["reveal_hours"], blackouts)
    found["tally_final"] = found["reveal_close"] + allowance
    found["execute"] = advance(found["tally_final"], timeline["audit_hours"], blackouts)
    return found, blackouts


def verdict(timeline: dict, found: dict, blackouts: list, packet: dict) -> str:
    if not packet["attested"]:
        return "held"
    allowance = timedelta(minutes=ALLOWANCE)
    cast, arrival = parse(packet["cast"]), parse(packet["arrival"])
    kind = packet["kind"]
    if kind == "comment":
        ok = found["receipt"] <= cast <= found["deliberation_end"] and arrival <= found["deliberation_end"] + allowance
    elif kind == "commit":
        ok = cast <= found["commit_close"] and arrival <= found["commit_close"] + allowance
    elif kind == "reveal":
        ok = found["reveal_open"] <= cast <= found["reveal_close"] and arrival <= found["tally_final"] and packet.get("bound", True)
    else:
        inside = any(begin <= cast < end for begin, end in blackouts)
        ok = cast >= found["execute"] and not inside and set(timeline["bindingnodes"]) <= set(packet.get("shares", []))
    return "valid" if ok else "invalid"


def deadline(found: dict, kind: str) -> Optional[datetime]:
    allowance = timedelta(minutes=ALLOWANCE)
    if kind == "comment":
        return found["deliberation_end"] + allowance
    if kind == "commit":
        return found["commit_close"] + allowance
    if kind == "reveal":
        return found["tally_final"]
    return None


def tally(timeline: dict, found: dict, blackouts: list, packets: list) -> tuple:
    verdicts = [verdict(timeline, found, blackouts, p) for p in packets]
    committers = {p["sender"] for p, v in zip(packets, verdicts) if p["kind"] == "commit" and v == "valid"}
    return Counter(verdicts), committers


def timelineproblems(validator: Draft202012Validator, timeline: Any) -> list:
    problems = sorted(f"{e.json_path}: {e.message[:140]}" for e in validator.iter_errors(timeline))
    if problems:
        return problems
    try:
        found, blackouts = derive(timeline)
        published = {name: parse(timeline["published"][name]) for name in CHECKPOINTS}
        for packet in timeline["packets"]:
            parse(packet["cast"]), parse(packet["arrival"])
    except ValueError as err:
        return [f"cannot derive checkpoints: {err}"]
    for key, low in MINIMUMS.items():
        if timeline[key] < low:
            problems.append(f"{key} is below the minimum of {low}")
    if timeline["deliberation_hours"] < DELIBERATION_MINIMUM[timeline["chamber"]]:
        problems.append(f"deliberation_hours is below the {timeline['chamber']} minimum of {DELIBERATION_MINIMUM[timeline['chamber']]}")
    for name in CHECKPOINTS:
        if published[name] != found[name]:
            problems.append(f"published {name} {show(published[name])} differs from derived {show(found[name])}")
    t0 = parse(timeline["t0"])
    for blackout in timeline["blackouts"]:
        begin, end, announced = parse(blackout["start"]), parse(blackout["end"]), parse(blackout["announced"])
        if end <= begin:
            problems.append("a blackout ends before it starts")
        if announced > t0:
            problems.append("a blackout was announced after the proposal")
        for name in ("commit_close", "reveal_close", "execute"):
            if begin <= found[name] < end:
                problems.append(f"{name} falls inside a blackout")
    for packet in timeline["packets"]:
        if parse(packet["arrival"]) < parse(packet["cast"]):
            problems.append(f"packet {packet['sender']} {packet['kind']} arrives before it was cast")
            continue
        computed = verdict(timeline, found, blackouts, packet)
        if computed != packet["expected"]:
            problems.append(f"packet {packet['sender']} {packet['kind']}: computed verdict {computed} but expected {packet['expected']}")
    packets = timeline["packets"]
    for packet in packets:
        limit = deadline(found, packet["kind"])
        cast = parse(packet["cast"])
        if limit is None or parse(packet["arrival"]) > limit or parse(packet["arrival"]) < cast:
            continue
        base = verdict(timeline, found, blackouts, packet)
        for arrival in (cast, max(cast, limit)):
            changed = verdict(timeline, found, blackouts, {**packet, "arrival": show(arrival)})
            if changed != base:
                problems.append(f"packet {packet['sender']} {packet['kind']}: arrival time changed the verdict")
    shuffled = list(packets)
    random.Random(SEED).shuffle(shuffled)
    if tally(timeline, found, blackouts, packets) != tally(timeline, found, blackouts, shuffled):
        problems.append("packet order changed the tally")
    committers = tally(timeline, found, blackouts, packets)[1]
    revealers = {p["sender"] for p in packets if p["kind"] == "reveal" and verdict(timeline, found, blackouts, p) == "valid"}
    expected = sorted(committers - revealers)
    if sorted(timeline["recordednonreveals"]) != expected:
        problems.append(f"recorded non-reveals differ from the committers who did not reveal; expected {expected}")
    return problems


def run(validator: Draft202012Validator, timelines: list) -> list:
    problems = {}
    for index, timeline in enumerate(timelines):
        name = timeline.get("timelineid") if isinstance(timeline, dict) else None
        found = timelineproblems(validator, timeline)
        if found:
            problems[name or f"position {index + 1}"] = found
    ids = [t["timelineid"] for t in timelines if isinstance(t, dict) and isinstance(t.get("timelineid"), str)]
    allowances = {t.get("allowance_minutes") for t in timelines if isinstance(t, dict)}
    return [
        ("every timeline validates, derives its checkpoints and replays its vectors", not problems, problems),
        ("timeline ids are unique", len(ids) == len(set(ids)), None),
        ("one fixed allowance for every timeline", allowances <= {ALLOWANCE}, sorted(str(a) for a in allowances)),
    ]


def goodtimeline() -> dict:
    def packet(sender, kind, origin, cast, arrival, expected, **extra):
        return {"sender": sender, "kind": kind, "origin": origin, "cast": cast, "arrival": arrival,
                "attested": True, "expected": expected, **extra}

    both = ["earth", "mars"]
    return {
        "timelineid": "sample", "chamber": "congress", "timescale": "monotonic", "allowance_minutes": 30,
        "t0": "2027-08-20T12:00:00Z", "deliberation_hours": 72, "commit_hours": 72, "reveal_hours": 24, "audit_hours": 48,
        "blackouts": [], "bindingnodes": both,
        "published": {"receipt": "2027-08-20T12:30:00Z", "deliberation_end": "2027-08-23T12:30:00Z",
                      "commit_close": "2027-08-26T12:30:00Z", "reveal_open": "2027-08-26T13:00:00Z",
                      "reveal_close": "2027-08-27T13:00:00Z", "tally_final": "2027-08-27T13:30:00Z",
                      "execute": "2027-08-29T13:30:00Z"},
        "packets": [
            packet("marsdelegate", "commit", "mars", "2027-08-26T12:29:30Z", "2027-08-26T12:51:30Z", "valid"),
            packet("earthdelegate", "commit", "earth", "2027-08-26T12:29:30Z", "2027-08-26T12:29:33Z", "valid"),
            packet("latedelegate", "commit", "other", "2027-08-26T12:30:01Z", "2027-08-26T12:30:04Z", "invalid"),
            packet("earthdelegate", "reveal", "earth", "2027-08-26T12:45:00Z", "2027-08-26T12:45:00Z", "invalid", bound=True),
            packet("marsdelegate", "execute", "mars", "2027-08-29T13:29:59Z", "2027-08-29T13:29:59Z", "invalid", shares=both),
            packet("marsdelegate", "execute", "mars", "2027-08-29T13:30:00Z", "2027-08-29T13:30:00Z", "valid", shares=both),
        ],
        "recordednonreveals": ["earthdelegate", "marsdelegate"],
        "standing": {"depositrequired": False, "silenceisconsent": False},
    }


def edit(change) -> dict:
    timeline = copy.deepcopy(goodtimeline())
    change(timeline)
    return timeline


EARLY = {"start": "2027-08-21T00:00:00Z", "end": "2027-08-22T00:00:00Z", "announced": "2027-01-15T00:00:00Z"}
LATE = {"start": "2027-08-21T00:00:00Z", "end": "2027-08-22T00:00:00Z", "announced": "2027-08-20T13:00:00Z"}
SEEDED = [
    ("an execution time with the extra half hour", lambda t: t["published"].update(execute="2027-08-29T14:00:00Z"), "published execute"),
    ("a shortened allowance", lambda t: t.update(allowance_minutes=10), "allowance_minutes"),
    ("a late cast counted as valid", lambda t: t["packets"][2].update(expected="valid"), "verdict"),
    ("an unattested cast time counted as valid", lambda t: t["packets"][0].update(attested=False), "computed verdict held"),
    ("an early reveal counted as valid", lambda t: t["packets"][3].update(expected="valid"), "verdict"),
    ("early execution counted as valid", lambda t: t["packets"][4].update(expected="valid"), "verdict"),
    ("execution without a Mars share", lambda t: t["packets"][5].update(shares=["earth"]), "verdict"),
    ("a blackout announced after the proposal", lambda t: t.update(blackouts=[LATE]), "announced after"),
    ("a clock that does not pause for a blackout", lambda t: t.update(blackouts=[EARLY]), "published deliberation_end"),
    ("a missing non-reveal record", lambda t: t.update(recordednonreveals=[]), "non-reveal"),
    ("a deposit requirement", lambda t: t["standing"].update(depositrequired=True), "depositrequired"),
    ("silence treated as consent", lambda t: t["standing"].update(silenceisconsent=True), "silenceisconsent"),
    ("a shortened audit window", lambda t: t.update(audit_hours=24), "audit_hours is below"),
    ("a non-monotonic time scale", lambda t: t.update(timescale="utc"), "timescale"),
    ("an extra field", lambda t: t.update(reward=1), "reward"),
]


def selftest(validator: Draft202012Validator) -> int:
    failed = 0
    clean = timelineproblems(validator, goodtimeline())
    failed += bool(clean)
    print(("pass " if not clean else "FAIL ") + f"a safe timeline has no problems {clean}")
    for label, change, expected in SEEDED:
        got = timelineproblems(validator, edit(change))
        ok = any(expected in problem for problem in got)
        failed += not ok
        print(("pass " if ok else "FAIL ") + f"seeded {label}: {got}")
    print("problems", failed)
    return 1 if failed else 0


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Replays recorded vote timelines against fairness rules.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root)
    try:
        validator = makevalidator(root / "schema" / "votetimeline.json")
        if args.selftest:
            return selftest(validator)
        results = run(validator, loadtimelines(root / "examples" / "votetimelines.yaml"))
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
