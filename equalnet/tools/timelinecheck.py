"""Replays recorded vote timelines against time-based fairness rules and tests the tally engine behind them.

Recorded timelines (default run). The checker reads recorded instants, parameters and packets, derives every
checkpoint from the parameters and tests the rules below. It casts, counts and executes nothing, and it cannot show
that a vote is just, that a clock is honest, or that a hash really matched. Instants are UTC-style Z times treated as a
continuous monotonic count with no leap seconds. A packet's attested flag and bound flag record the results of outside
checks; the checker does not recompute them.

Derived checkpoints (every deadline after a blackout start is pushed past the blackout plus the allowance):
  receipt = t0 + allowance
  deliberation_end = receipt + deliberation clear hours
  commit_close = deliberation_end + commit clear hours
  reveal_open = commit_close + allowance
  reveal_close = reveal_open + reveal clear hours
  tally_final = reveal_close + allowance
  execute = tally_final + audit clear hours        (one rule; no extra half hour)

Rules checked: the allowance is one fixed value; published checkpoints equal derived ones; phases meet their minimum
lengths; blackouts are announced before the proposal and no deadline falls inside one; each packet gets its expected
verdict (valid, invalid, or held when its cast time is unattested); arrival time changes no verdict inside the
allowance; packet order changes no tally; execution needs a share from every binding node; every non-reveal is
recorded; no deposit is required and silence is never consent.

Tally engine (--selftest, --mutants). Durations are integer milliseconds on a monotonic scale, with execution =
tally-final + audit + grace and grace 0 unless declared. TAI minus UTC is tabulated from 1972 (37 s since 2017-01-01);
the offset is kept at 37 after the table because resolution 5 of the 28th CGPM makes UTC continuous from 2027-05-20,
an assumption that a leap second announced earlier would break. A packet counts when its attested cast time lies in
the window, it arrives by the deadline, it reveals a choice and the reveal matches its commitment; unattested packets
are held, silent voters are never counted, the earliest valid cast of a voter wins and a tie fails. Each mutant is a
deliberate fault that some property must catch.

Usage:
  python timelinecheck.py [ROOT] [--selftest] [--mutants] [--examples N]
ROOT holds schema/votetimeline.json and examples/votetimelines.yaml and defaults to the directory above tools.
Exit codes: 0 all checks passed, 1 a check failed or a mutant survived, 2 the input data was malformed or the usage wrong.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
import sys
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

try:
    import yaml
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError
except ImportError:
    yaml = None
    Draft202012Validator = None
    SchemaError = ValueError

ROOT = Path(__file__).resolve().parent.parent
ALLOWANCE = 30
MINIMUMS = {"commit_hours": 72, "reveal_hours": 24, "audit_hours": 48}
DELIBERATION_MINIMUM = {"congress": 72, "senate": 168}
FORMAT = "%Y-%m-%dT%H:%M:%SZ"
CHECKPOINTS = ("receipt", "deliberation_end", "commit_close", "reveal_open", "reveal_close", "tally_final", "execute")
SEED = 20261213
MAXBYTES = 400_000
LEAPS = ((1972, 1, 1, 10), (1972, 7, 1, 11), (1973, 1, 1, 12), (1974, 1, 1, 13), (1975, 1, 1, 14), (1976, 1, 1, 15),
         (1977, 1, 1, 16), (1978, 1, 1, 17), (1979, 1, 1, 18), (1980, 1, 1, 19), (1981, 7, 1, 20), (1982, 7, 1, 21),
         (1983, 7, 1, 22), (1985, 7, 1, 23), (1988, 1, 1, 24), (1990, 1, 1, 25), (1991, 1, 1, 26), (1992, 7, 1, 27),
         (1993, 7, 1, 28), (1994, 7, 1, 29), (1996, 1, 1, 30), (1997, 7, 1, 31), (1999, 1, 1, 32), (2006, 1, 1, 33),
         (2009, 1, 1, 34), (2012, 7, 1, 35), (2015, 7, 1, 36), (2017, 1, 1, 37))
EPOCH = date(1970, 1, 1).toordinal()
PRIORITY = {"valid": 0, "unrevealed": 1, "mismatch": 2, "late": 3, "outside": 4, "held": 5}


class DataError(ValueError):
    """Raised when input data is malformed."""


def loadtext(path: Path) -> str:
    try:
        if path.stat().st_size > MAXBYTES:
            raise DataError(f"{path} is larger than {MAXBYTES} bytes")
        return path.read_text(encoding="utf-8")
    except OSError as err:
        raise DataError(f"cannot read {path}: {err}") from err


def needlibraries() -> None:
    if yaml is None or Draft202012Validator is None:
        raise DataError("PyYAML and jsonschema are required to replay recorded timelines")


def makevalidator(path: Path) -> Draft202012Validator:
    needlibraries()
    try:
        schema = json.loads(loadtext(path))
        Draft202012Validator.check_schema(schema)
    except (json.JSONDecodeError, SchemaError) as err:
        raise DataError(f"bad schema {path}: {err}") from err
    return Draft202012Validator(schema)


def loadtimelines(path: Path) -> list:
    needlibraries()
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
        t0 = parse(timeline["t0"])
        announced = [parse(b["announced"]) for b in timeline["blackouts"]]
        for packet in timeline["packets"]:
            parse(packet["cast"])
            parse(packet["arrival"])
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
    for blackout, noted in zip(timeline["blackouts"], announced):
        begin, end = parse(blackout["start"]), parse(blackout["end"])
        if end <= begin:
            problems.append("a blackout ends before it starts")
        if noted > t0:
            problems.append("a blackout was announced after the proposal")
        for name in ("commit_close", "reveal_close", "execute"):
            if begin <= found[name] < end:
                problems.append(f"{name} falls inside a blackout")
    packets = timeline["packets"]
    for packet in packets:
        if parse(packet["arrival"]) < parse(packet["cast"]):
            problems.append(f"packet {packet['sender']} {packet['kind']} arrives before it was cast")
            continue
        computed = verdict(timeline, found, blackouts, packet)
        if computed != packet["expected"]:
            problems.append(f"packet {packet['sender']} {packet['kind']}: computed verdict {computed} but expected {packet['expected']}")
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
    ("a calendar date that does not exist", lambda t: t.update(t0="2027-02-30T00:00:00Z"), "cannot derive checkpoints"),
]


def replay_selftest(validator: Draft202012Validator) -> int:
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


def unixday(y: int, m: int, d: int) -> int:
    return (date(y, m, d).toordinal() - EPOCH) * 86400


STARTS = [(unixday(y, m, d), off) for y, m, d, off in LEAPS]


def utc_to_tai_ms(y, m, d, hh, mm, ss, ms=0) -> int:
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (y, m, d, hh, mm, ss, ms)):
        raise ValueError("all fields must be integers")
    day = unixday(y, m, d)
    if day < STARTS[0][0]:
        raise ValueError("UTC before 1972 is not supported")
    if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 60 and 0 <= ms <= 999):
        raise ValueError("a time field is out of range")
    label = day + hh * 3600 + mm * 60 + ss
    if ss == 60:
        index = next((i for i, (u, _) in enumerate(STARTS) if i > 0 and u == day + 86400), None)
        if hh != 23 or mm != 59 or index is None:
            raise ValueError("there is no leap second at that time")
        offset = STARTS[index - 1][1]
    else:
        offset = [off for u, off in STARTS if u <= label][-1]
    return (label + offset) * 1000 + ms


def tai_to_utc(tai_ms: int) -> tuple:
    s, ms = divmod(tai_ms, 1000)
    index = None
    for i, (u, off) in enumerate(STARTS):
        if u + off <= s:
            index = i
    if index is None:
        raise ValueError("TAI before 1972 is not supported")
    u = s - STARTS[index][1]
    if index + 1 < len(STARTS) and u >= STARTS[index + 1][0]:
        d = date.fromordinal(STARTS[index + 1][0] // 86400 + EPOCH - 1)
        return (d.year, d.month, d.day, 23, 59, 60, ms)
    days, sod = divmod(u, 86400)
    d = date.fromordinal(days + EPOCH)
    return (d.year, d.month, d.day, sod // 3600, sod % 3600 // 60, sod % 60, ms)


def naive_add(utc: tuple, add_ms: int) -> tuple:
    y, m, d, hh, mm, ss, ms = utc
    total = (unixday(y, m, d) + hh * 3600 + mm * 60 + ss) * 1000 + ms + add_ms
    s, msr = divmod(total, 1000)
    days, sod = divmod(s, 86400)
    dd = date.fromordinal(days + EPOCH)
    return (dd.year, dd.month, dd.day, sod // 3600, sod % 3600 // 60, sod % 60, msr)


@dataclass(frozen=True)
class Params:
    open_ms: int
    window_ms: int
    allowance_ms: int
    tally_ms: int
    audit_ms: int
    grace_ms: int = 0

    def __post_init__(self):
        values = (self.open_ms, self.window_ms, self.allowance_ms, self.tally_ms, self.audit_ms, self.grace_ms)
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in values) or self.window_ms < 1:
            raise ValueError("durations are non-negative integers of milliseconds and the window is at least 1")


def checkpoints(p: Params, arrivals=(), bug: Optional[str] = None) -> dict:
    close = p.open_ms + p.window_ms
    limit = close + p.allowance_ms
    if bug == "blackout_shift" and arrivals:
        limit = max(limit, max(arrivals))
    tally_final = limit + p.tally_ms
    execution = tally_final + p.audit_ms + p.grace_ms
    if bug == "no_audit":
        execution = tally_final + p.grace_ms
    if bug == "plus30":
        execution += 1_800_000
    return {"open": p.open_ms, "close": close, "deadline": limit, "tally_final": tally_final, "execution": execution}


def neutrality_ok(max_owlt_ms: int, allowance_ms: int) -> bool:
    return max_owlt_ms <= allowance_ms


def compare(published: dict, derived: dict) -> list:
    return [(name, key, published[name][key] - derived[name][key]) for name in sorted(derived) for key in derived[name] if published[name][key] != derived[name][key]]


def execution_display(open_utc: tuple, p: Params, bug: Optional[str] = None) -> tuple:
    total = p.window_ms + p.allowance_ms + p.tally_ms + p.audit_ms + p.grace_ms
    if bug == "wallclock":
        return naive_add(open_utc, total)
    return tai_to_utc(utc_to_tai_ms(*open_utc) + total)


@dataclass(frozen=True)
class Packet:
    voter: str
    commit: str
    arrival_ms: int
    cast_ms: Optional[int]
    reveal: Optional[tuple]


def commitment(voter: str, choice: str, salt: str) -> str:
    return hashlib.sha256(f"{voter}|{choice}|{salt}".encode()).hexdigest()


def classify(p: Params, cp: dict, x: Packet, bug: Optional[str]) -> tuple:
    cast = x.cast_ms
    if cast is None:
        if bug != "count_unattested":
            return "held", None
        cast = x.arrival_ms
    t = x.arrival_ms if bug == "arrival_window" else cast
    low = t > p.open_ms if bug == "open_exclusive" else t >= p.open_ms
    high = t < cp["close"] if bug == "close_exclusive" else t <= cp["close"]
    if not (low and high):
        return "outside", None
    if x.arrival_ms > cp["deadline"] and bug != "late_counted":
        return "late", None
    if x.reveal is None:
        return ("valid", "yes") if bug == "count_unrevealed" else ("unrevealed", None)
    choice, salt = x.reveal
    if choice not in ("yes", "no"):
        return "mismatch", None
    if bug != "skip_commit" and commitment(x.voter, choice, salt) != x.commit:
        return "mismatch", None
    return "valid", choice


def count_votes(p: Params, packets, electorate, bug: Optional[str] = None) -> dict:
    cp = checkpoints(p)
    by_voter = {}
    for x in packets:
        by_voter.setdefault(x.voter, []).append(x)
    status, yes, no = {}, 0, 0
    for voter, group in by_voter.items():
        if voter not in electorate:
            status[voter] = "not_in_electorate"
            continue
        results = [(classify(p, cp, x, bug), x) for x in group]
        if bug == "first_in_list":
            valid = [r for r in results if r[0][0] == "valid"]
            (state, choice), _ = valid[0] if valid else results[0]
        else:
            (state, choice), _ = min(results, key=lambda r: (PRIORITY[r[0][0]], r[1].cast_ms if r[1].cast_ms is not None else float("inf"), r[1].commit, r[1].arrival_ms))
        status[voter] = state
        yes += state == "valid" and choice == "yes"
        no += state == "valid" and choice == "no"
    silent = tuple(sorted(v for v in electorate if v not in by_voter))
    for v in silent:
        status[v] = "silent"
    if bug == "silence_yes":
        yes += len(silent)
    passed = yes >= no if bug == "tie_pass" else yes > no
    return {"yes": yes, "no": no, "outcome": "pass" if passed else "fail", "status": status, "silent": silent}


def vote(voter, choice, cast, arrival=None, salt="s", ok=True, attested=True, reveal=True):
    commit = commitment(voter, choice, salt)
    return Packet(voter, commit, cast if arrival is None else arrival, cast if attested else None, (choice, salt if ok else salt + "x") if reveal else None)


def scenario(rng):
    p = Params(rng.randrange(0, 10 ** 6) * 1000, rng.randrange(1, 50) * 1000, rng.choice([0, 500, 1500, 60000]), rng.randrange(0, 30) * 1000, rng.randrange(0, 30) * 1000, rng.choice([0, 0, 0, 1000]))
    cp = checkpoints(p)
    voters = [f"v{i}" for i in range(8)]
    packets = []
    for v in voters:
        for _ in range(rng.choice([0, 1, 1, 1, 2])):
            choice, salt = rng.choice(["yes", "no"]), str(rng.randrange(10 ** 6))
            cast = rng.choice([p.open_ms - 1, p.open_ms, cp["close"], cp["close"] + 1]) if rng.random() < 0.4 else rng.randrange(p.open_ms - 5000, cp["close"] + 5000)
            owlt = rng.choice([0, p.allowance_ms, rng.randrange(0, p.allowance_ms + 1), p.allowance_ms + 1])
            packets.append(Packet(v, commitment(v, choice, salt), cast + owlt, cast if rng.random() < 0.85 else None,
                                  (choice, salt + ("x" if rng.random() < 0.1 else "")) if rng.random() < 0.85 else None))
    return p, voters, packets


MINI = Params(1000, 10000, 500, 1000, 1000, 0)


def prop_order(rng, bug):
    p, v, pk = scenario(rng)
    shuffled = pk[:]
    rng.shuffle(shuffled)
    return count_votes(p, pk, v, bug) == count_votes(p, shuffled, v, bug)


def prop_neutral(rng, bug):
    p, v, pk = scenario(rng)
    cp = checkpoints(p)
    a, b = [], []
    for x in pk:
        if x.cast_ms is None or x.cast_ms > cp["deadline"]:
            a.append(x)
            b.append(x)
        else:
            a.append(replace(x, arrival_ms=x.cast_ms))
            b.append(replace(x, arrival_ms=rng.randint(x.cast_ms, cp["deadline"])))
    return count_votes(p, a, v, bug) == count_votes(p, b, v, bug)


def prop_unattested(rng, bug):
    p, v, pk = scenario(rng)
    base = count_votes(p, pk, v, bug)
    close = checkpoints(p)["close"]
    extra = [vote(f"u{i}", "yes", rng.randint(p.open_ms, close), attested=False) for i in range(3)]
    r = count_votes(p, pk + extra, v + [f"u{i}" for i in range(3)], bug)
    return (r["yes"], r["no"], r["outcome"]) == (base["yes"], base["no"], base["outcome"]) and all(r["status"][f"u{i}"] == "held" for i in range(3))


def prop_silence(rng, bug):
    p, v, pk = scenario(rng)
    base = count_votes(p, pk, v, bug)
    r = count_votes(p, pk, v + ["s1", "s2", "s3"], bug)
    return (r["yes"], r["no"], r["outcome"]) == (base["yes"], base["no"], base["outcome"]) and {"s1", "s2", "s3"} <= set(r["silent"])


def prop_commit(rng, bug):
    good, bad = count_votes(MINI, [vote("a", "yes", 5000)], ["a"], bug), count_votes(MINI, [vote("a", "yes", 5000, ok=False)], ["a"], bug)
    return good["yes"] == 1 and bad["yes"] == 0 and bad["status"]["a"] == "mismatch"


def prop_reveal(rng, bug):
    r = count_votes(MINI, [vote("a", "yes", 5000, reveal=False)], ["a"], bug)
    return r["yes"] == 0 and r["no"] == 0 and r["status"]["a"] == "unrevealed"


def prop_execution(rng, bug):
    p, _, _ = scenario(rng)
    cp = checkpoints(p, arrivals=[p.open_ms + 10 ** 9], bug=bug)
    expected = p.open_ms + p.window_ms + p.allowance_ms + p.tally_ms + p.audit_ms + p.grace_ms
    return cp["execution"] == expected and checkpoints(p, arrivals=[p.open_ms + 10 ** 9], bug=bug) == checkpoints(p, bug=bug) == {**checkpoints(p), "execution": expected}


def prop_boundaries(rng, bug):
    cp = checkpoints(MINI)
    open_, close, limit = MINI.open_ms, cp["close"], cp["deadline"]
    pk = [vote("v1", "yes", open_), vote("v2", "yes", close), vote("v3", "yes", open_ - 1), vote("v4", "yes", close + 1), vote("v5", "yes", close, arrival=limit), vote("v6", "yes", close, arrival=limit + 1)]
    r = count_votes(MINI, pk, [x.voter for x in pk], bug)
    return r["status"] == {"v1": "valid", "v2": "valid", "v3": "outside", "v4": "outside", "v5": "valid", "v6": "late"} and r["yes"] == 3


def prop_timescale(rng, bug):
    day = rng.choice([30, 31])
    open_utc = (2016, 12, day, rng.randrange(0, 24), rng.randrange(0, 60), rng.randrange(0, 60), 0)
    p = Params(0, rng.randrange(1, 3 * 86400) * 1000, rng.randrange(0, 600) * 1000, rng.randrange(0, 600) * 1000, rng.randrange(0, 600) * 1000, 0)
    total = p.window_ms + p.allowance_ms + p.tally_ms + p.audit_ms
    shown = execution_display(open_utc, p, bug)
    return shown == tai_to_utc(utc_to_tai_ms(*open_utc) + total) and utc_to_tai_ms(*shown) - utc_to_tai_ms(*open_utc) == total


def prop_tie(rng, bug):
    tie = count_votes(MINI, [vote("a", "yes", 5000), vote("b", "no", 5000)], ["a", "b"], bug)
    win = count_votes(MINI, [vote("a", "yes", 5000), vote("b", "yes", 5000), vote("c", "no", 5000)], ["a", "b", "c"], bug)
    return tie["outcome"] == "fail" and win["outcome"] == "pass"


def prop_earliest(rng, bug):
    one = vote("a", "yes", 5000, salt="s1")
    two = vote("a", "no", 4000, salt="s2")
    return all(count_votes(MINI, order, ["a"], bug)["no"] == 1 and count_votes(MINI, order, ["a"], bug)["yes"] == 0 for order in ([one, two], [two, one]))


PROPERTIES = {"order invariance": prop_order, "distance neutrality": prop_neutral, "unattested held": prop_unattested, "silence not consent": prop_silence,
              "commit binding": prop_commit, "recorded non-reveal": prop_reveal, "exact checkpoints": prop_execution, "boundary inclusion": prop_boundaries,
              "time-scale arithmetic": prop_timescale, "tie fails": prop_tie, "earliest cast wins": prop_earliest}
MUTANTS = ("arrival_window", "count_unattested", "skip_commit", "count_unrevealed", "silence_yes", "first_in_list", "late_counted",
           "close_exclusive", "open_exclusive", "tie_pass", "no_audit", "plus30", "blackout_shift", "wallclock")
VECTORS = [
    ("short, one day", (2026, 12, 20, 0, 0, 0, 0), Params(0, 86400000, 1500000, 3600000, 7200000), 98700, (2026, 12, 21, 3, 25, 0, 0)),
    ("earth only, no allowance", (2026, 12, 20, 0, 0, 0, 0), Params(0, 3600000, 0, 600000, 1800000), 6000, (2026, 12, 20, 1, 40, 0, 0)),
    ("one week", (2026, 12, 20, 12, 0, 0, 0), Params(0, 604800000, 2700000, 7200000, 86400000), 701100, (2026, 12, 28, 14, 45, 0, 0)),
    ("across the continuous-UTC date", (2027, 5, 19, 23, 0, 0, 0), Params(0, 43200000, 1340000, 1800000, 3600000), 49940, (2027, 5, 20, 12, 52, 20, 0)),
    ("across the 2016 leap second", (2016, 12, 31, 12, 0, 0, 0), Params(0, 86400000, 60000, 60000, 60000), 86580, (2017, 1, 1, 12, 2, 59, 0)),
]


def examples_run(prop, bug, n) -> bool:
    return all(prop(random.Random(SEED + i), bug) for i in range(n))


def hypothesis_run(n):
    try:
        from hypothesis import HealthCheck, given, settings, strategies as st
    except ImportError:
        return None
    failures = []

    def make(prop):
        @settings(max_examples=n, derandomize=True, database=None, deadline=None, suppress_health_check=list(HealthCheck))
        @given(st.integers(min_value=0, max_value=2 ** 32 - 1))
        def check(seed):
            assert prop(random.Random(seed), None)
        return check

    for name, prop in PROPERTIES.items():
        try:
            make(prop)()
        except AssertionError:
            failures.append(name)
    return failures


def raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def engine_selftest(n: int) -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    derived, published, padded = {}, {}, {}
    for name, open_utc, p, span_s, expected_utc in VECTORS:
        start = utc_to_tai_ms(*open_utc)
        cp = checkpoints(replace(p, open_ms=start))
        derived[name] = cp
        published[name] = dict(cp)
        padded[name] = {**cp, "execution": cp["execution"] + 1_800_000}
        expect(f"{name}: execution is {span_s} s after opening and shows as {expected_utc[:6]}", cp["execution"] - start == span_s * 1000 and tai_to_utc(cp["execution"]) == expected_utc)
        expect(f"{name}: the display function agrees", execution_display(open_utc, Params(0, p.window_ms, p.allowance_ms, p.tally_ms, p.audit_ms)) == expected_utc)
    expect("zero mismatch between the derived and tabulated checkpoints across the five timelines", compare(published, derived) == [])
    gaps = compare(padded, derived)
    expect("a published execution time with 30 minutes added is found in all five, each by 1,800,000 ms", len(gaps) == 5 and all(g[1] == "execution" and g[2] == 1_800_000 for g in gaps))
    expect("a declared grace is the only way to add time", checkpoints(replace(MINI, grace_ms=1_800_000))["execution"] == checkpoints(MINI)["execution"] + 1_800_000)
    a, b, c = (utc_to_tai_ms(2016, 12, 31, 23, 59, 59), utc_to_tai_ms(2016, 12, 31, 23, 59, 60), utc_to_tai_ms(2017, 1, 1, 0, 0, 0))
    expect("the leap second sits between 23:59:59 and 00:00:00, one second apart each", b - a == 1000 and c - b == 1000)
    expect("those instants convert back, with 23:59:60 shown", tai_to_utc(b) == (2016, 12, 31, 23, 59, 60, 0) and tai_to_utc(a) == (2016, 12, 31, 23, 59, 59, 0) and tai_to_utc(c) == (2017, 1, 1, 0, 0, 0, 0))
    expect("the day of a leap second lasts 86,401 seconds", utc_to_tai_ms(2017, 1, 1, 0, 0, 0) - utc_to_tai_ms(2016, 12, 31, 0, 0, 0) == 86_401_000)
    expect("TAI minus UTC is 37 seconds in December 2026", utc_to_tai_ms(2026, 12, 14, 0, 0, 0) // 1000 - unixday(2026, 12, 14) == 37)
    rng = random.Random(SEED)
    samples = [(rng.randrange(1972, 2031), rng.randrange(1, 13), rng.randrange(1, 28), rng.randrange(24), rng.randrange(60), rng.randrange(60), rng.randrange(1000)) for _ in range(2000)]
    expect("UTC to TAI to UTC round-trips on 2,000 random instants from 1972 to 2030", all(tai_to_utc(utc_to_tai_ms(*s)) == s for s in samples))
    leaps = [(2015, 6, 30), (2012, 6, 30), (1998, 12, 31), (2016, 12, 31)]
    expect("a leap second can be written on its own days and every round trip holds", all(tai_to_utc(utc_to_tai_ms(*d, 23, 59, 60, 0)) == (*d, 23, 59, 60, 0) for d in leaps))
    refused = (lambda: utc_to_tai_ms(2016, 6, 30, 23, 59, 60), lambda: utc_to_tai_ms(2016, 12, 31, 12, 0, 60), lambda: utc_to_tai_ms(1971, 1, 1, 0, 0, 0), lambda: utc_to_tai_ms(2026, 2, 30, 0, 0, 0), lambda: Params(0, 0, 0, 0, 0), lambda: Params(0, 1, -1, 0, 0), lambda: tai_to_utc(0))
    expect("a leap second on a day without one, a time before 1972, a bad date and a bad parameter are refused", all(raises(r) for r in refused))
    expect("the allowance must cover the longest light time for the timeline to be distance neutral", neutrality_ok(499_005, 1_500_000) and not neutrality_ok(499_005, 300_000))
    for name, prop in PROPERTIES.items():
        expect(f"property holds on {n} examples: {name}", examples_run(prop, None, n))
    result = hypothesis_run(max(50, n // 3))
    if result is None:
        print("skipped the Hypothesis run because hypothesis is not installed")
    else:
        expect(f"the same properties hold under Hypothesis (failures: {result or 'none'})", not result)
    print("problems", failed)
    return 1 if failed else 0


def mutants(n: int) -> int:
    print("mutant | killed | by")
    survived = 0
    for bug in MUTANTS:
        killers = [name for name, prop in PROPERTIES.items() if not examples_run(prop, bug, n)]
        survived += not killers
        print(f"{bug} | {'yes' if killers else 'NO'} | {', '.join(killers) or '-'}")
    print(f"kill rate {len(MUTANTS) - survived} of {len(MUTANTS)} on {n} examples a property")
    return 1 if survived else 0


def report(results: list) -> int:
    failed = 0
    for name, ok, detail in results:
        failed += not bool(ok)
        shown = "" if detail is None or (isinstance(detail, (list, dict)) and not detail) else " " + str(detail)
        print(("pass " if ok else "FAIL ") + name + shown)
    print("problems", failed)
    return 1 if failed else 0


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Replays recorded vote timelines against fairness rules and tests the tally engine.")
    parser.add_argument("root", nargs="?", default=str(ROOT))
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--mutants", action="store_true")
    parser.add_argument("--examples", type=int, default=300)
    args = parser.parse_args(argv)
    if not 10 <= args.examples <= 5000:
        print("examples must be between 10 and 5000", file=sys.stderr)
        return 2
    root = Path(args.root)
    codes = []
    try:
        if args.selftest or not args.mutants:
            validator = makevalidator(root / "schema" / "votetimeline.json")
        if args.selftest:
            codes += [replay_selftest(validator), engine_selftest(args.examples)]
        if args.mutants:
            codes.append(mutants(args.examples))
        if not args.selftest and not args.mutants:
            codes.append(report(run(validator, loadtimelines(root / "examples" / "votetimelines.yaml"))))
    except (DataError, KeyError, TypeError) as err:
        print(f"data error: {err}", file=sys.stderr)
        return 2
    return max(codes)


if __name__ == "__main__":
    sys.exit(main())
