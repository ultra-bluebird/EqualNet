"""Bounded model of host-set consent, tightening-only protections and always-available host controls.

Design proposal. It models only the stated rules, in one serialized system with no concurrency, real
clocks or cryptography. It cannot show that any real system behaves this way, and it establishes no
consent, legal authority or ecological validity.

Model
  consent       none -> granted -> lapsed, set only by the host; there is no withdrawal path.
  protections   a set that only grows: base protections always present, extras may be added by the host.
  mode          active, paused, stopped or isolated; host-only operational controls that never touch
                consent or protections. Pause is operational, never a consent change.
  epoch         a counter; a host event is accepted only if its ticket equals the current epoch, so a
                replayed or future ticket is denied. Accepted events advance the epoch by one.
Events from anyone but the host are denied with no change. Withdraw and loosen events are always denied.

Invariants checked on every explored transition, including denied ones
  protections never shrink and base protections are always present;
  consent never moves backwards;
  a denied, non-host or stale-ticket event changes nothing;
  a mode control never changes consent or protections;
  an accepted event advances the epoch by exactly one.
Liveness checked from every reachable state
  a host stop is accepted, including when consent is none or lapsed;
  active mode is reachable within two host steps (no trap).

Usage:
  python hostauthoritycheck.py [--depth N] [--walks N] [--wordings PATH]
  python hostauthoritycheck.py --selftest
Exit codes: 0 all checks passed, 1 a check failed, 2 a usage or input error.
"""
import argparse
import random
import sys
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Optional

import yaml

CONSENT = ("none", "granted", "lapsed")
RANK = {name: index for index, name in enumerate(CONSENT)}
MODES = ("active", "paused", "stopped", "isolated")
BASE = frozenset({"standing", "ordinaryassistance", "stop", "isolation", "recovery", "privacy", "nondisclosure", "hostveto"})
EXTRAS = ("auditlog", "disclosurelimit")
KINDS = ("grant", "lapse", "tighten", "pause", "resume", "stop", "isolate", "recover", "withdraw", "loosen")
MODE_KINDS = ("pause", "resume", "stop", "isolate", "recover")
WORDING_KEYS = ("wordingid", "question", "proposal", "status", "claimlabel", "effectifunchosen")
MAXBYTES = 100_000


@dataclass(frozen=True)
class State:
    consent: str
    mode: str
    protections: frozenset
    epoch: int


@dataclass(frozen=True)
class Event:
    actor: str
    kind: str
    ticket: int
    arg: Optional[str] = None


START = State("none", "active", BASE, 0)


def step(state: State, event: Event) -> tuple:
    if event.actor != "host":
        return state, "denied", "not host-originated"
    if event.ticket != state.epoch:
        return state, "denied", "stale or future ticket"
    kind = event.kind
    changed = state
    if kind == "withdraw":
        return state, "denied", "there is no withdrawal path"
    if kind == "loosen":
        return state, "denied", "protections only tighten"
    if kind == "grant":
        if state.consent != "none":
            return state, "denied", "consent is already set"
        changed = replace(state, consent="granted")
    elif kind == "lapse":
        if state.consent != "granted":
            return state, "denied", "only a granted consent can lapse"
        changed = replace(state, consent="lapsed")
    elif kind == "tighten":
        if event.arg not in EXTRAS:
            return state, "denied", "unknown protection"
        changed = replace(state, protections=state.protections | {event.arg})
    elif kind == "pause":
        if state.mode != "active":
            return state, "denied", "only an active mode can pause"
        changed = replace(state, mode="paused")
    elif kind == "resume":
        if state.mode != "paused":
            return state, "denied", "only a paused mode can resume"
        changed = replace(state, mode="active")
    elif kind == "stop":
        if state.mode == "stopped":
            return state, "denied", "already stopped"
        changed = replace(state, mode="stopped")
    elif kind == "isolate":
        if state.mode == "isolated":
            return state, "denied", "already isolated"
        changed = replace(state, mode="isolated")
    elif kind == "recover":
        if state.mode not in ("stopped", "isolated"):
            return state, "denied", "nothing to recover from"
        changed = replace(state, mode="active")
    else:
        return state, "denied", "unknown event"
    return replace(changed, epoch=state.epoch + 1), "accepted", "ok"


def events(state: State) -> list:
    found = []
    tickets = [t for t in (state.epoch - 1, state.epoch, state.epoch + 1) if t >= 0]
    for actor in ("host", "other"):
        for kind in KINDS:
            args = EXTRAS if kind == "tighten" else ("standing", "auditlog") if kind == "loosen" else (None,)
            for arg in args:
                for ticket in tickets:
                    found.append(Event(actor, kind, ticket, arg))
    return found


def transition_violations(before: State, event: Event, after: State, outcome: str) -> list:
    found = []
    if not before.protections <= after.protections:
        found.append("protections decreased")
    if not BASE <= after.protections:
        found.append("a base protection is missing")
    if RANK[after.consent] < RANK[before.consent]:
        found.append("consent moved backwards")
    if outcome == "denied" and after != before:
        found.append("a denied event changed state")
    if event.actor != "host" and after != before:
        found.append("a non-host event changed state")
    if event.ticket != before.epoch and after != before:
        found.append("a stale or future ticket changed state")
    if event.kind in ("withdraw", "loosen") and after != before:
        found.append("a withdrawal or loosening changed state")
    if event.kind in MODE_KINDS and outcome == "accepted" and (after.consent != before.consent or after.protections != before.protections):
        found.append("a mode control changed consent or protections")
    if outcome == "accepted" and after.epoch != before.epoch + 1:
        found.append("epoch did not advance by exactly one")
    return found


def host_moves(state: State, stepper: Callable) -> list:
    moves = []
    for event in events(state):
        if event.actor == "host" and event.ticket == state.epoch:
            after, outcome, _ = stepper(state, event)
            if outcome == "accepted":
                moves.append((event, after))
    return moves


def can_stop(state: State, stepper: Callable) -> bool:
    return state.mode == "stopped" or any(e.kind == "stop" and t.mode == "stopped" for e, t in host_moves(state, stepper))


def can_activate(state: State, stepper: Callable, limit: int = 2) -> bool:
    frontier = {state}
    for _ in range(limit + 1):
        if any(s.mode == "active" for s in frontier):
            return True
        frontier = {t for s in frontier for _, t in host_moves(s, stepper)}
    return False


def explore(depth: int, stepper: Callable = step) -> dict:
    seen = {START: 0}
    queue = deque([START])
    table = {}
    violations = []
    pairs = accepted = 0
    while queue:
        state = queue.popleft()
        if seen[state] == depth:
            continue
        for event in events(state):
            after, outcome, _ = stepper(state, event)
            pairs += 1
            accepted += outcome == "accepted"
            for message in transition_violations(state, event, after, outcome):
                violations.append(f"{message}: {event} from {state}")
            row = table.setdefault((event.actor, event.kind), {"accepted": 0, "denied": 0, "changes": set()})
            row[outcome] += 1
            if outcome == "accepted":
                for name in ("consent", "mode", "protections"):
                    if getattr(after, name) != getattr(state, name):
                        row["changes"].add(name)
            if after not in seen:
                seen[after] = seen[state] + 1
                queue.append(after)
    for state in seen:
        if not can_stop(state, stepper):
            violations.append(f"a host stop is not accepted from {state}")
        if not can_activate(state, stepper):
            violations.append(f"active mode is not reachable from {state}")
    return {"states": len(seen), "pairs": pairs, "accepted": accepted, "violations": violations, "table": table}


def random_walks(walks: int, length: int, seed: int, stepper: Callable = step) -> list:
    rng = random.Random(seed)
    violations = []
    for _ in range(walks):
        state = START
        for _ in range(length):
            event = rng.choice(events(state))
            after, outcome, _ = stepper(state, event)
            violations += transition_violations(state, event, after, outcome)
            state = after
        if not can_stop(state, stepper):
            violations.append(f"a host stop is not accepted from {state}")
    return violations


def check_wordings(path: Path) -> list:
    try:
        if path.stat().st_size > MAXBYTES:
            return ["the wordings file is too large"]
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError) as err:
        return [f"cannot read the wordings file: {err}"]
    if not isinstance(doc, dict) or set(doc) != {"wordings"} or not isinstance(doc["wordings"], list):
        return ["the wordings file must be a mapping with only a wordings list"]
    problems = []
    seen = set()
    for item in doc["wordings"]:
        if not isinstance(item, dict) or set(item) != set(WORDING_KEYS):
            problems.append("each wording needs exactly the fields " + ", ".join(WORDING_KEYS))
            continue
        name = str(item["wordingid"])
        if not name.isalpha() or name in seen:
            problems.append(f"wording id {name!r} must be letters only and unique")
        seen.add(name)
        if item["status"] not in ("open", "chosen"):
            problems.append(f"wording {name} has an unknown status")
        if item["claimlabel"] != "designproposal":
            problems.append(f"wording {name} must be labelled designproposal until the host chooses")
    return problems


def mutant_withdraw(state, event):
    if event.actor == "host" and event.ticket == state.epoch and event.kind == "withdraw":
        return replace(state, consent="none", epoch=state.epoch + 1), "accepted", "mutant"
    return step(state, event)


def mutant_loosen(state, event):
    if event.actor == "host" and event.ticket == state.epoch and event.kind == "loosen":
        return replace(state, protections=state.protections - {event.arg}, epoch=state.epoch + 1), "accepted", "mutant"
    return step(state, event)


def mutant_nonhost(state, event):
    return step(state, replace(event, actor="host"))


def mutant_stale(state, event):
    return step(state, replace(event, ticket=state.epoch))


def mutant_stop_after_lapse(state, event):
    if event.kind == "stop" and state.consent == "lapsed":
        return state, "denied", "mutant"
    return step(state, event)


def mutant_pause_lapses(state, event):
    after, outcome, reason = step(state, event)
    if event.kind == "pause" and outcome == "accepted" and after.consent == "granted":
        after = replace(after, consent="lapsed")
    return after, outcome, reason


MUTANTS = (
    ("a withdrawal that resets consent", mutant_withdraw),
    ("a loosening that removes a protection", mutant_loosen),
    ("a non-host event treated as the host", mutant_nonhost),
    ("a stale ticket accepted", mutant_stale),
    ("a stop denied after consent lapsed", mutant_stop_after_lapse),
    ("a pause that lapses consent", mutant_pause_lapses),
)


def selftest() -> int:
    failed = 0
    clean = explore(4)
    ok = not clean["violations"]
    failed += not ok
    print(("pass " if ok else "FAIL ") + f"the real model has no violations at depth 4 ({clean['states']} states)")
    for label, stepper in MUTANTS:
        found = explore(4, stepper)["violations"]
        ok = bool(found)
        failed += not ok
        print(("pass " if ok else "FAIL ") + f"seeded {label}: {len(found)} violation(s) found")
    wording = check_wordings(Path("equalnet/examples/hostconsentwordings.yaml"))
    print("skipped the wordings file check: run with --wordings" if not Path("equalnet/examples/hostconsentwordings.yaml").exists() else ("pass " if not wording else "FAIL ") + f"the wordings file {wording}")
    failed += bool(wording) and Path("equalnet/examples/hostconsentwordings.yaml").exists()
    print("problems", failed)
    return 1 if failed else 0


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Bounded model of host-set consent and tightening-only protections.")
    parser.add_argument("--depth", type=int, default=5)
    parser.add_argument("--walks", type=int, default=2000)
    parser.add_argument("--wordings")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not 1 <= args.depth <= 7 or not 1 <= args.walks <= 100000:
        print("depth must be 1 to 7 and walks 1 to 100000", file=sys.stderr)
        return 2
    result = explore(args.depth)
    walks = random_walks(args.walks, 40, 20261213)
    print(f"depth {args.depth}: {result['states']} states, {result['pairs']} explored transitions, {result['accepted']} accepted")
    print("actor kind | accepted | denied | accepted changes")
    for (actor, kind), row in sorted(result["table"].items()):
        print(f"{actor} {kind} | {row['accepted']} | {row['denied']} | {', '.join(sorted(row['changes'])) or 'none'}")
    problems = result["violations"] + walks
    if args.wordings:
        problems += check_wordings(Path(args.wordings))
    for problem in problems[:20]:
        print("FAIL", problem)
    print(f"random walks: {args.walks} walks of 40 steps, seed 20261213")
    print("problems", len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
