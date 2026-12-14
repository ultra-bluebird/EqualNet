"""Advisory model of trustee seats for beings that cannot take part, with a hash-chained audit trail and a tabletop exercise.

Design proposal. Nothing here is a real guardian body, and no real body was tested. The rules draw on the structure of real
arrangements: two guardians nominated by different bodies (the Whanganui River's Te Pou Tupua), an advisory or scientific
body kept apart from the guardians (the Atrato River's advisory team and the Mar Menor's scientific committee), and a duty
that rests on the guardians and not on the being.
Input is not consent. A trustee can record only delegatedinput. Any other consent state, or a record that counts as consent,
is rejected, and a trustee's input never changes a party's own consent state.
Seats. A seat needs a nomination by one body, a declaration of interests, which may be empty, and an appointment confirmed
by a different body. A party is under-represented, which is noted and never blocks anything, when it has fewer than two active
seats or fewer than two different nominating bodies. A missing trustee is never read as consent or as an objection.
Conflicts. A trustee whose declared interests, written as kind:counterparty, meet the counterparties of a proposal may not give
input on it and must recuse. A later declaration is accepted and noted as late.
Recall. A recall needs a petition with the same reason and a decision by a body that is neither the trustee nor its
nominator. A recall ends the seat from its time. Earlier input stays on record as given, flagged as given by a trustee since
recalled.
Audit trail. Every entry carries the hash of the previous one, an append-only SHA-256 chain with no delete or edit kind.
Tampering, deletion and reordering break the chain. The chain shows integrity, not authorship: signing needs keys.

Usage:
  python trusteeseats.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import hashlib
import json
import sys

REASONS = ("undisclosed_interest", "absence", "breach_of_duty", "interest_changed")
STATES = ("notasked", "requested", "granted", "declined", "withdrawn", "paused", "cannotbeasked", "delegatedinput")
KINDS = ("nominate", "declare_interest", "appoint", "input", "recuse", "petition_recall", "recall", "expire")
GENESIS = "0" * 64


def canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def link(prev: str, body: dict) -> str:
    return hashlib.sha256((prev + canon(body)).encode()).hexdigest()


class Log:
    def __init__(self):
        self.entries = []

    def append(self, kind: str, actor: str, payload: dict, t: int) -> dict:
        if not isinstance(t, int) or isinstance(t, bool) or not isinstance(kind, str) or not isinstance(actor, str) or not actor:
            raise ValueError("an entry needs a kind, an actor and an integer time")
        prev = self.entries[-1]["hash"] if self.entries else GENESIS
        body = {"seq": len(self.entries), "kind": kind, "actor": actor, "payload": payload, "t": t}
        entry = {**body, "prev": prev, "hash": link(prev, body)}
        self.entries.append(entry)
        return entry


def verify_chain(entries) -> list:
    problems, prev = [], GENESIS
    for i, e in enumerate(entries):
        body = {k: e[k] for k in ("seq", "kind", "actor", "payload", "t")}
        if e["seq"] != i:
            problems.append(f"entry {i}: the sequence number is {e['seq']}")
        if e["prev"] != prev:
            problems.append(f"entry {i}: the link to the previous entry is broken")
        if e["hash"] != link(e["prev"], body):
            problems.append(f"entry {i}: the content does not match its hash")
        prev = e["hash"]
    return problems


def replay(entries) -> dict:
    nominations, interests, seats, petitions, recusals = {}, {}, {}, {}, set()
    accepted, rejected, notes, inputs = [], [], [], []
    last_t = None

    def active(trustee, t):
        s = seats.get(trustee)
        return s is not None and s["status"] == "active" and t < s["term_end"]

    for e in entries:
        k, p, t, who = e["kind"], e["payload"], e["t"], e["actor"]
        reason = None
        if last_t is not None and t < last_t:
            reason = "time goes backwards"
        elif k not in KINDS:
            reason = "unknown kind"
        elif k == "nominate":
            if p["trustee"] in nominations:
                reason = "already nominated"
            else:
                nominations[p["trustee"]] = {"party": p["party"], "nominator": p["nominator"]}
        elif k == "declare_interest":
            late = p["trustee"] in seats
            interests[p["trustee"]] = sorted(set(interests.get(p["trustee"], [])) | set(p["interests"]))
            if late:
                notes.append((e["seq"], "late declaration by a trustee already seated"))
        elif k == "appoint":
            n = nominations.get(p["trustee"])
            if n is None or n["party"] != p["party"]:
                reason = "no matching nomination"
            elif p["trustee"] not in interests:
                reason = "no declaration of interests on file"
            elif p["appointer"] == n["nominator"]:
                reason = "the appointing body must differ from the nominating body"
            elif p["trustee"] in seats or p["term_end"] <= t:
                reason = "already seated or a term that has already ended"
            else:
                seats[p["trustee"]] = {"party": p["party"], "nominator": n["nominator"], "appointer": p["appointer"], "term_end": p["term_end"], "status": "active", "ended": None}
        elif k == "input":
            if not active(p["trustee"], t):
                reason = "the trustee does not hold an active seat"
            elif p["consent_state"] != "delegatedinput":
                reason = "a trustee can record only delegatedinput"
            elif p["counts_as_consent"] is not False:
                reason = "delegated input never counts as consent"
            elif (p["trustee"], p["proposal"]) in recusals:
                reason = "the trustee has recused from this proposal"
            elif {i.split(":", 1)[-1] for i in interests.get(p["trustee"], [])} & set(p["counterparties"]):
                reason = "conflict of interest, recusal required"
            else:
                party = seats[p["trustee"]]["party"]
                live = [s for s in seats.values() if s["party"] == party and s["status"] == "active" and t < s["term_end"]]
                if len(live) < 2 or len({s["nominator"] for s in live}) < 2:
                    notes.append((e["seq"], "the party is under-represented"))
                inputs.append({"seq": e["seq"], "trustee": p["trustee"], "proposal": p["proposal"], "state": "delegatedinput"})
        elif k == "recuse":
            if who != p["trustee"]:
                reason = "only the trustee can recuse"
            else:
                recusals.add((p["trustee"], p["proposal"]))
        elif k == "petition_recall":
            if p["trustee"] not in seats or p["reason"] not in REASONS or not p["petitioner"] or p["petitioner"] == p["trustee"]:
                reason = "a petition needs a seated trustee, a listed reason and a petitioner who is someone else"
            else:
                petitions.setdefault(p["trustee"], []).append(p["reason"])
        elif k == "recall":
            s = seats.get(p["trustee"])
            if s is None or s["status"] != "active":
                reason = "no active seat to recall"
            elif p["decided_by"] in (p["trustee"], s["nominator"]):
                reason = "the decision must come from a body that is neither the trustee nor its nominator"
            elif p["reason"] not in petitions.get(p["trustee"], []):
                reason = "no petition with that reason"
            else:
                s["status"], s["ended"] = "recalled", t
        elif k == "expire":
            s = seats.get(p["trustee"])
            if s is None or s["status"] != "active" or t < s["term_end"]:
                reason = "the term has not ended"
            else:
                s["status"], s["ended"] = "expired", t
        last_t = t if reason is None else last_t
        (rejected.append((e["seq"], reason)) if reason else accepted.append(e["seq"]))
    flagged = [i for i in inputs if seats[i["trustee"]]["status"] == "recalled"]
    return {"accepted": accepted, "rejected": rejected, "notes": notes, "inputs": inputs, "seats": seats, "recalled_input": [i["seq"] for i in flagged]}


def tabletop() -> Log:
    log = Log()
    day = 86_400_000
    log.append("nominate", "community-assembly", {"party": "laketal", "trustee": "trustee-a", "nominator": "community-assembly"}, 1 * day)
    log.append("nominate", "science-panel", {"party": "laketal", "trustee": "trustee-b", "nominator": "science-panel"}, 1 * day)
    log.append("declare_interest", "trustee-a", {"trustee": "trustee-a", "interests": ["employment:fishery-coop"]}, 2 * day)
    log.append("declare_interest", "trustee-b", {"trustee": "trustee-b", "interests": []}, 2 * day)
    log.append("appoint", "science-panel", {"party": "laketal", "trustee": "trustee-a", "appointer": "science-panel", "term_end": 400 * day}, 3 * day)
    log.append("appoint", "community-assembly", {"party": "laketal", "trustee": "trustee-b", "appointer": "community-assembly", "term_end": 400 * day}, 3 * day)
    log.append("input", "trustee-a", {"party": "laketal", "trustee": "trustee-a", "proposal": "p1", "counterparties": ["fishery-coop"], "consent_state": "delegatedinput", "counts_as_consent": False}, 10 * day)
    log.append("recuse", "trustee-a", {"trustee": "trustee-a", "proposal": "p1"}, 10 * day)
    log.append("input", "trustee-b", {"party": "laketal", "trustee": "trustee-b", "proposal": "p1", "counterparties": ["fishery-coop"], "consent_state": "delegatedinput", "counts_as_consent": False}, 11 * day)
    log.append("input", "trustee-b", {"party": "laketal", "trustee": "trustee-b", "proposal": "p1", "counterparties": ["fishery-coop"], "consent_state": "granted", "counts_as_consent": True}, 11 * day)
    log.append("declare_interest", "trustee-b", {"trustee": "trustee-b", "interests": ["financial:mining-co"]}, 20 * day)
    log.append("petition_recall", "observer-x", {"trustee": "trustee-b", "petitioner": "observer-x", "reason": "undisclosed_interest"}, 21 * day)
    log.append("recall", "review-panel", {"trustee": "trustee-b", "decided_by": "review-panel", "reason": "undisclosed_interest"}, 25 * day)
    log.append("input", "trustee-b", {"party": "laketal", "trustee": "trustee-b", "proposal": "p2", "counterparties": ["mining-co"], "consent_state": "delegatedinput", "counts_as_consent": False}, 30 * day)
    log.append("input", "trustee-a", {"party": "laketal", "trustee": "trustee-a", "proposal": "p2", "counterparties": ["mining-co"], "consent_state": "delegatedinput", "counts_as_consent": False}, 31 * day)
    return log


def main() -> int:
    results = []

    def expect(label, ok):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label)

    log = tabletop()
    out = replay(log.entries)
    print("tabletop on a fictional hypothetical lake ecosystem | seq | kind | actor | outcome")
    rejected = dict(out["rejected"])
    for e in log.entries:
        print(f"{e['seq']} | {e['kind']} | {e['actor']} | " + ("rejected: " + rejected[e["seq"]] if e["seq"] in rejected else "accepted"))
    for seq, note in out["notes"]:
        print(f"note on entry {seq}: {note}")
    print(f"input still on record from the since-recalled trustee: entries {out['recalled_input']}")
    expect("the chain of the tabletop verifies", verify_chain(log.entries) == [])
    expect("a conflicted trustee cannot give input, and the recusal is accepted", rejected.get(6) == "conflict of interest, recusal required" and 7 not in rejected)
    expect("the other trustee's delegated input is accepted and is not consent", 8 not in rejected and out["inputs"][0]["state"] == "delegatedinput")
    expect("a trustee cannot record granted or counted-as-consent input", rejected.get(9) == "a trustee can record only delegatedinput")
    expect("a late declaration is noted and a recall by an independent panel after a petition is accepted", any("late declaration" in n for _, n in out["notes"]) and 12 not in rejected and out["seats"]["trustee-b"]["status"] == "recalled")
    expect("a recalled trustee cannot give further input, and the earlier input stays on record, flagged", rejected.get(13) == "the trustee does not hold an active seat" and out["recalled_input"] == [8])
    expect("the remaining trustee has no interest in that proposal's counterparty, so its input is accepted", 14 not in rejected)
    expect("a party left with one active seat is noted as under-represented and nothing is blocked", any("under-represented" in n for _, n in out["notes"]) and 14 not in rejected)
    for field, mutate in (("payload", lambda e: e["payload"].update({"interests": ["x"]})), ("hash", lambda e: e.update(hash="f" * 64)), ("kind", lambda e: e.update(kind="recall"))):
        copy_ = [dict(e, payload=dict(e["payload"])) for e in log.entries]
        mutate(copy_[3])
        expect(f"an altered {field} breaks the chain", bool(verify_chain(copy_)))
    expect("deleting an entry breaks the chain", bool(verify_chain(log.entries[:5] + log.entries[6:])))
    expect("reordering two entries breaks the chain", bool(verify_chain(log.entries[:4] + [log.entries[5], log.entries[4]] + log.entries[6:])))
    expect("there is no kind that edits or deletes an entry", not {"delete", "edit", "amend", "remove"} & set(KINDS))
    expect("every consent state other than delegatedinput is refused for a trustee", all(_state_refused(s) for s in STATES if s != "delegatedinput"))
    tiny = Log()
    tiny.append("nominate", "body-1", {"party": "p", "trustee": "t", "nominator": "body-1"}, 1)
    tiny.append("appoint", "body-1", {"party": "p", "trustee": "t", "appointer": "body-2", "term_end": 100}, 2)
    tiny.append("declare_interest", "t", {"trustee": "t", "interests": []}, 3)
    tiny.append("appoint", "body-1", {"party": "p", "trustee": "t", "appointer": "body-1", "term_end": 100}, 4)
    tiny.append("appoint", "body-2", {"party": "p", "trustee": "t", "appointer": "body-2", "term_end": 100}, 5)
    r = dict(replay(tiny.entries)["rejected"])
    expect("an appointment needs a declaration, and the appointing body must differ from the nominating body", r[1] == "no declaration of interests on file" and r[3] == "the appointing body must differ from the nominating body" and 4 not in r)
    t2 = Log()
    for kind, actor, payload, t in (("nominate", "b1", {"party": "p", "trustee": "t", "nominator": "b1"}, 1), ("declare_interest", "t", {"trustee": "t", "interests": []}, 2), ("appoint", "b2", {"party": "p", "trustee": "t", "appointer": "b2", "term_end": 50}, 3),
                                    ("recall", "b1", {"trustee": "t", "decided_by": "b1", "reason": "absence"}, 4), ("petition_recall", "t", {"trustee": "t", "petitioner": "t", "reason": "absence"}, 5),
                                    ("petition_recall", "q", {"trustee": "t", "petitioner": "q", "reason": "absence"}, 6), ("recall", "b3", {"trustee": "t", "decided_by": "b3", "reason": "breach_of_duty"}, 7),
                                    ("input", "t", {"party": "p", "trustee": "t", "proposal": "x", "counterparties": [], "consent_state": "delegatedinput", "counts_as_consent": False}, 60), ("expire", "b1", {"trustee": "t"}, 40), ("expire", "b1", {"trustee": "t"}, 3)):
        t2.append(kind, actor, payload, t)
    r2 = dict(replay(t2.entries)["rejected"])
    expect("a recall by the nominator, a petition by the trustee itself, a recall with another reason, an input after the term and an early expiry are all refused", all(i in r2 for i in (3, 4, 6, 7, 8, 9)) and 5 not in r2)
    expect("bad entries are refused when appended", all(_raises(c) for c in (lambda: Log().append("input", "", {}, 1), lambda: Log().append("input", "a", {}, 1.5), lambda: Log().append(3, "a", {}, 1))))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _state_refused(state: str) -> bool:
    log = Log()
    log.append("nominate", "b1", {"party": "p", "trustee": "t", "nominator": "b1"}, 1)
    log.append("declare_interest", "t", {"trustee": "t", "interests": []}, 2)
    log.append("appoint", "b2", {"party": "p", "trustee": "t", "appointer": "b2", "term_end": 50}, 3)
    log.append("input", "t", {"party": "p", "trustee": "t", "proposal": "x", "counterparties": [], "consent_state": state, "counts_as_consent": False}, 4)
    return dict(replay(log.entries)["rejected"]).get(3) == "a trustee can record only delegatedinput"


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
