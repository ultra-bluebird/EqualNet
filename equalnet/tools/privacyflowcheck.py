"""Advisory checker for typed privacy-class records of data flows, with a leakage gap analysis.

Design proposal. Each flow record names its class (host-local, primitives-only, bounded-telemetry or host-released),
purpose, scope, retention, accountability, review, access equivalence and action approval. This checks that the
records are well formed and consistent with their class and reports what is still unresolved. It does not grant any
permission, move any data, or establish consent: a record whose host review is not recorded is reported as blocked
pending review. The assignments in the example file are proposals for the host to accept, change or refuse.
The project's ALN syntax is not available here, so the records are YAML and carry the same fields.

Class rules. host-local: nothing leaves the host and there are no destinations. primitives-only: the record lists
the minimum outputs and retention is none. bounded-telemetry: named destinations, finite retention in days, and a
host permission that is scope-bound and has an expiry. host-released: only the listed authorized items leave, and
while the list is empty nothing leaves.
Tightening only. tightening_only(old, new) lists every way a revision is weaker: a looser class, longer retention, a
new destination, a wider scope, leaving the host, weaker approval, or any loss on withdrawal. A revision is accepted
only when the list is empty.
Gap analysis. For helper data the exposed bits are n minus k, and for location reports the total privacy parameter
is the per-report value times the report count. Both are compared with a cap that only the host can choose, and an
unchosen cap is reported as unresolved. A larger exposed or total value means more leakage.

Usage:
  python privacyflowcheck.py [--flows PATH] [--selftest]
Exit codes: 0 records are well formed, 1 a record is malformed or a self-test failed, 2 a usage or input error.
"""
import argparse
import math
import sys
from pathlib import Path

import yaml

CLASSES = ("host-local", "primitives-only", "bounded-telemetry", "host-released")
STRICT = {"host-local": 3, "primitives-only": 2, "bounded-telemetry": 1, "host-released": 0}
RETENTION = {"none": 0, "session": 1, "days": 2, "until-withdrawn": 3}
LABELS = ("evidence", "assumption", "self-description", "design proposal", "project policy", "law")
REQUIRED = ("flowid", "data", "privacyclass", "purpose", "scope", "retention", "leaves_host", "destinations",
            "accountability", "review", "access_equivalence", "withdrawal_effect", "action_approval", "evidencelabel")
DEFAULTFLOWS = Path(__file__).resolve().parent.parent / "examples" / "privacyflows.yaml"
MAXBYTES = 500_000


def text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def load(path: Path) -> list:
    try:
        if path.stat().st_size > MAXBYTES:
            raise ValueError("the file is too large")
        flows = yaml.safe_load(path.read_text(encoding="utf-8"))["flows"]
    except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError) as err:
        raise ValueError(f"cannot read the flows {path}: {err}") from err
    if not isinstance(flows, list) or not flows:
        raise ValueError("flows must be a non-empty list")
    return flows


def validate(flow) -> tuple:
    errors, unresolved = [], []
    if not isinstance(flow, dict):
        return ["a flow must be a mapping"], []
    missing = [f for f in REQUIRED if f not in flow]
    if missing:
        return [f"missing fields {missing}"], []
    label = flow["flowid"] if text(flow["flowid"]) else "?"

    def err(message):
        errors.append(f"{label}: {message}")

    for field in ("data", "purpose", "accountability", "access_equivalence"):
        if not text(flow[field]):
            err(f"{field} must be text")
    scope = flow["scope"]
    if not (isinstance(scope, list) and scope and all(text(s) for s in scope)):
        err("scope must be a non-empty list of text")
    cls = flow["privacyclass"]
    if cls not in CLASSES:
        err(f"class must be one of {CLASSES}")
    ret = flow["retention"]
    if not isinstance(ret, dict) or ret.get("kind") not in RETENTION:
        err(f"retention kind must be one of {tuple(RETENTION)}")
        ret = {"kind": "?"}
    elif ret["kind"] == "days":
        days = ret.get("days")
        if days is None:
            unresolved.append(f"{label}: the retention days are not chosen")
        elif isinstance(days, bool) or not isinstance(days, int) or days < 1:
            err("retention days must be an integer of at least 1")
    elif ret.get("days") is not None:
        err("days apply only to retention kind days")
    if not isinstance(flow["leaves_host"], bool):
        err("leaves_host must be true or false")
    dest = flow["destinations"]
    if not (isinstance(dest, list) and all(text(d) for d in dest)):
        err("destinations must be a list of text")
        dest = []
    unresolved.extend(f"{label}: destination {d!r} is not named" for d in dest if d.startswith("unnamed"))
    review = flow["review"]
    if not isinstance(review, dict) or not isinstance(review.get("host_reviewed"), bool):
        err("review must record host_reviewed as true or false")
    elif review["host_reviewed"] and not (text(review.get("reviewer")) and text(str(review.get("date") or ""))):
        err("a recorded host review needs a reviewer and a date")
    if flow["withdrawal_effect"] != "none":
        err("withdrawal must have no effect on standing, protections or ordinary assistance")
    if flow["action_approval"] != "required":
        err("action approval must be required")
    if flow["evidencelabel"] not in LABELS:
        err(f"evidencelabel must be one of {LABELS}")
    leaves = flow["leaves_host"]
    if cls == "host-local" and (leaves is not False or dest):
        err("a host-local flow must not leave the host or name destinations")
    if cls == "primitives-only":
        outputs = flow.get("outputs")
        if not (isinstance(outputs, list) and outputs and all(text(o) for o in outputs)):
            err("a primitives-only flow must list its minimum outputs")
        if ret.get("kind") != "none":
            err("a primitives-only flow keeps nothing, so retention must be none")
    if cls == "bounded-telemetry":
        if leaves is not True or not dest:
            err("a bounded-telemetry flow must name its destinations")
        if ret.get("kind") != "days":
            err("a bounded-telemetry flow needs finite retention in days")
        permission = flow.get("permission")
        if not isinstance(permission, dict) or not isinstance(permission.get("granted"), bool) or permission.get("scope_bound") is not True:
            err("a bounded-telemetry flow needs a scope-bound permission record")
        else:
            if permission["granted"] is not True:
                unresolved.append(f"{label}: the host has not granted permission")
            if not text(permission.get("expires") or ""):
                unresolved.append(f"{label}: the permission has no expiry")
    if cls == "host-released":
        items = flow.get("authorized_items")
        if not (isinstance(items, list) and all(text(i) for i in items)):
            err("a host-released flow must list its authorized items, possibly none")
        elif bool(items) != (leaves is True):
            err("a host-released flow leaves the host exactly when items are authorized")
        elif not items:
            unresolved.append(f"{label}: no release is authorized, so nothing leaves")
    leak = flow.get("leakage", {"kind": "none"})
    kind = leak.get("kind") if isinstance(leak, dict) else None
    if kind == "helperbits":
        bits, cap = leak.get("exposed_bits"), leak.get("exposed_bits_cap")
        if isinstance(bits, bool) or not isinstance(bits, int) or bits < 0 or (cap is not None and (isinstance(cap, bool) or not isinstance(cap, int) or cap < 0)):
            err("helperbits needs integer exposed_bits and an integer or null cap")
        elif cap is None:
            unresolved.append(f"{label}: the exposed-bits cap is not chosen")
    elif kind == "privacybudget":
        for key in ("eps_each", "eps_total_cap"):
            v = leak.get(key)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0):
                err(f"{key} must be a positive number or null")
        n = leak.get("reports_per_window")
        if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n < 1):
            err("reports_per_window must be an integer of at least 1 or null")
        if any(leak.get(k) is None for k in ("eps_each", "reports_per_window", "eps_total_cap")):
            unresolved.append(f"{label}: the per-report value, the report count or the total cap is not chosen")
    elif kind != "none":
        err("leakage kind must be none, helperbits or privacybudget")
    if isinstance(review, dict) and review.get("host_reviewed") is False:
        unresolved.append(f"{label}: blocked pending host review")
    return errors, unresolved


def gap(flow: dict) -> str:
    leak = flow.get("leakage", {"kind": "none"})
    kind = leak.get("kind")
    if kind == "helperbits":
        bits, cap = leak["exposed_bits"], leak["exposed_bits_cap"]
        if cap is None:
            return f"{bits} bits exposed if the data leaves the host, no cap chosen"
        return f"{bits} bits exposed, within the cap of {cap}" if bits <= cap else f"{bits} bits exposed, over the cap of {cap} by {bits - cap}"
    if kind == "privacybudget":
        each, n, cap = leak.get("eps_each"), leak.get("reports_per_window"), leak.get("eps_total_cap")
        if each is None or n is None:
            return "per-report value or report count not chosen, so the total is unknown"
        total = each * n
        if cap is None:
            return f"total {total:g}, no cap chosen"
        return f"total {total:g}, within the cap of {cap:g}" if total <= cap else f"total {total:g}, over the cap of {cap:g}"
    return "no leakage measure applies"


def retentionkey(ret: dict) -> tuple:
    days = ret.get("days")
    return (RETENTION[ret["kind"]], days if isinstance(days, (int, float)) else (math.inf if ret["kind"] == "days" else 0))


def tightening_only(old: dict, new: dict) -> list:
    problems = []
    if STRICT[new["privacyclass"]] < STRICT[old["privacyclass"]]:
        problems.append("the class is weaker")
    if retentionkey(new["retention"]) > retentionkey(old["retention"]):
        problems.append("retention is longer")
    if new["leaves_host"] and not old["leaves_host"]:
        problems.append("data now leaves the host")
    if not set(new["destinations"]) <= set(old["destinations"]):
        problems.append("a destination was added")
    if not set(new["scope"]) <= set(old["scope"]):
        problems.append("the scope is wider")
    if new["action_approval"] != "required":
        problems.append("action approval is weaker")
    if new["withdrawal_effect"] != "none":
        problems.append("withdrawal now has an effect")
    return problems


def base() -> dict:
    return {
        "flowid": "demo", "data": "demo data", "privacyclass": "host-local", "purpose": "demo", "scope": ["demo scope"],
        "retention": {"kind": "session"}, "leaves_host": False, "destinations": [], "accountability": "the host",
        "review": {"host_reviewed": False, "reviewer": None, "date": None}, "access_equivalence": "unchanged",
        "withdrawal_effect": "none", "action_approval": "required", "evidencelabel": "design proposal",
    }


def variant(**changes) -> dict:
    flow = base()
    flow.update(changes)
    return flow


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    expect("a well formed host-local flow has no errors and is blocked pending review", validate(base())[0] == [] and any("blocked pending host review" in u for u in validate(base())[1]))
    cases = [
        ("a host-local flow that leaves the host", variant(leaves_host=True)),
        ("a host-local flow with a destination", variant(destinations=["somewhere"])),
        ("an unknown class", variant(privacyclass="public")),
        ("a primitives-only flow with retention", variant(privacyclass="primitives-only", outputs=["a flag"], retention={"kind": "session"})),
        ("a primitives-only flow with no outputs", variant(privacyclass="primitives-only", retention={"kind": "none"})),
        ("bounded telemetry with no destinations", variant(privacyclass="bounded-telemetry", leaves_host=True, retention={"kind": "days", "days": 7}, permission={"granted": True, "scope_bound": True, "expires": "x"})),
        ("bounded telemetry with unbounded retention", variant(privacyclass="bounded-telemetry", leaves_host=True, destinations=["a"], retention={"kind": "until-withdrawn"}, permission={"granted": True, "scope_bound": True, "expires": "x"})),
        ("bounded telemetry with a permission that is not scope-bound", variant(privacyclass="bounded-telemetry", leaves_host=True, destinations=["a"], retention={"kind": "days", "days": 7}, permission={"granted": True, "scope_bound": False, "expires": "x"})),
        ("a host-released flow leaving with no items", variant(privacyclass="host-released", leaves_host=True, authorized_items=[])),
        ("a host-released flow with items that stays", variant(privacyclass="host-released", authorized_items=["x"])),
        ("withdrawal with an effect", variant(withdrawal_effect="loses assistance")),
        ("approval that is not required", variant(action_approval="optional")),
        ("a review recorded without a reviewer", variant(review={"host_reviewed": True, "reviewer": None, "date": None})),
        ("negative retention days", variant(privacyclass="bounded-telemetry", leaves_host=True, destinations=["a"], retention={"kind": "days", "days": -3}, permission={"granted": True, "scope_bound": True, "expires": "x"})),
        ("a missing field", {k: v for k, v in base().items() if k != "purpose"}),
        ("a flow that is not a mapping", "text"),
        ("a bad leakage record", variant(leakage={"kind": "helperbits", "exposed_bits": -1, "exposed_bits_cap": None})),
    ]
    for label, flow in cases:
        expect(f"{label} is rejected", bool(validate(flow)[0]))
    reviewed = variant(review={"host_reviewed": True, "reviewer": "the host", "date": "2026-12-14"})
    expect("a recorded review lifts the block", not any("blocked" in u for u in validate(reviewed)[1]))
    expect("an unchosen helper-data cap is unresolved", "no cap chosen" in gap(variant(leakage={"kind": "helperbits", "exposed_bits": 63, "exposed_bits_cap": None})))
    expect("helper bits over a cap are reported with the excess", "over the cap of 16 by 47" in gap(variant(leakage={"kind": "helperbits", "exposed_bits": 63, "exposed_bits_cap": 16})))
    expect("the total privacy parameter is the per-report value times the count", "total 0.4" in gap(variant(leakage={"kind": "privacybudget", "eps_each": 0.008, "reports_per_window": 50, "eps_total_cap": 0.1})) and "over the cap" in gap(variant(leakage={"kind": "privacybudget", "eps_each": 0.008, "reports_per_window": 50, "eps_total_cap": 0.1})))
    expect("a budget within its cap is reported as within", "within the cap" in gap(variant(leakage={"kind": "privacybudget", "eps_each": 0.001, "reports_per_window": 50, "eps_total_cap": 0.1})))
    tele = variant(privacyclass="bounded-telemetry", leaves_host=True, destinations=["a"], retention={"kind": "days", "days": 30}, scope=["one", "two"])
    expect("an identical revision has no downgrade", tightening_only(tele, dict(tele)) == [])
    expect("a revision that tightens is accepted", tightening_only(tele, {**tele, "privacyclass": "primitives-only", "retention": {"kind": "days", "days": 7}, "scope": ["one"], "destinations": []}) == [])
    expect("a looser class is a downgrade", "the class is weaker" in tightening_only(base(), {**base(), "privacyclass": "bounded-telemetry"}))
    expect("longer retention is a downgrade", "retention is longer" in tightening_only(tele, {**tele, "retention": {"kind": "days", "days": 60}}) and "retention is longer" in tightening_only(base(), {**base(), "retention": {"kind": "until-withdrawn"}}))
    expect("a new destination, a wider scope and leaving the host are downgrades", len(tightening_only(base(), {**base(), "destinations": ["x"], "scope": ["demo scope", "more"], "leaves_host": True})) == 3)
    expect("unchosen retention days count as the longest", "retention is longer" in tightening_only(tele, {**tele, "retention": {"kind": "days", "days": None}}))
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory privacy-class record checker.")
    parser.add_argument("--flows", default=str(DEFAULTFLOWS))
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        flows = load(Path(args.flows))
    except ValueError as err:
        print(err, file=sys.stderr)
        return 2
    bad, open_items = 0, []
    print("flow | class | retention | leaves host | leakage gap")
    for flow in flows:
        errors, unresolved = validate(flow)
        for message in errors:
            print("ERROR " + message)
        bad += len(errors)
        open_items.extend(unresolved)
        if not errors:
            ret = flow["retention"]
            kept = ret["kind"] if ret["kind"] != "days" else f"days {ret['days']}"
            print(f"{flow['flowid']} | {flow['privacyclass']} | {kept} | {flow['leaves_host']} | {gap(flow)}")
    print(f"{len(flows)} flows, {bad} errors, {len(open_items)} unresolved items")
    for item in open_items:
        print("unresolved " + item)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
