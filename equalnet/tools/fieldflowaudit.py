"""Advisory field-flow audit: static reads of protected fields and metamorphic noninterference.

Design proposal. Two checks, both read-only:
  static   an AST scan of Python files that reports every path from a decision function to code that
           reads a protected field (tier and CyberRank fields) or a credit-only field (anchor, DID,
           addresses). It sees only literal keys, attributes, parameter names and getattr names. Any
           subscript with a computed key is counted as an unresolved read, never as safe. Functions with
           the same name in different files are merged, which can only add paths.
  dynamic  a metamorphic test: mutate the protected or credit fields many times and assert that the
           decision output never changes, and run a guarded copy that raises when the decision code
           reads one of those keys at all. A decision function must take one dict and return JSON data.
Neither check proves absence of a flow. The dynamic check covers only the sampled records. The real
interfaces of the project tools are not known here, so the tools are not called by this file.

Linkage trade-off for credit fields (written finding, not code): a plain hash of an anchor is the same in
every artifact, so artifacts stay linkable to one another. A per-artifact keyed pseudonym removes that
linkage but needs a host-held key whose loss or disclosure breaks or restores linkage. The host chooses.

Usage:
  python fieldflowaudit.py --scan PATH [PATH ...] [--fields protected|credit] [--strictunknown]
  python fieldflowaudit.py --selftest
Exit codes: 0 no flow found, 1 a flow found or a self-test failed, 2 a usage or input error.
"""
import argparse
import ast
import copy
import json
import random
import string
import sys
from collections import deque
from pathlib import Path

PROTECTED = frozenset({"tier", "cyberrank", "cyberstate", "activelifetime", "absolutestability", "companiondetermination", "delegatedinput"})
CREDIT = frozenset({"anchor", "did", "address", "addresses", "attribution", "creditanchor"})
DECISION = ("allow", "deny", "decide", "gate", "verdict", "eligib", "route", "priorit", "rank", "score", "approve", "authorize", "posture")
MAXBYTES = 500_000


class Scan(ast.NodeVisitor):
    def __init__(self, keys):
        self.keys = keys
        self.reads = set()
        self.calls = set()
        self.dynamic = 0

    def literal(self, node):
        return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None

    def visit_Subscript(self, node):
        key = self.literal(node.slice)
        if key in self.keys:
            self.reads.add(key)
        elif not isinstance(node.slice, (ast.Constant, ast.Slice)):
            self.dynamic += 1
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if node.attr in self.keys:
            self.reads.add(node.attr)
        self.generic_visit(node)

    def visit_Call(self, node):
        func = node.func
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
        if name:
            self.calls.add(name)
        if name in ("get", "pop", "setdefault", "getattr", "hasattr") and node.args:
            index = 1 if name in ("getattr", "hasattr") else 0
            if len(node.args) > index:
                key = self.literal(node.args[index])
                if key in self.keys:
                    self.reads.add(key)
                elif key is None:
                    self.dynamic += 1
        self.generic_visit(node)


def scan_source(source: str, keys) -> dict:
    functions = {}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scan = Scan(keys)
            for argument in node.args.args + node.args.kwonlyargs:
                if argument.arg in keys:
                    scan.reads.add(argument.arg)
            for statement in node.body:
                scan.visit(statement)
            record = functions.setdefault(node.name, {"reads": set(), "calls": set(), "dynamic": 0})
            record["reads"] |= scan.reads
            record["calls"] |= scan.calls
            record["dynamic"] += scan.dynamic
    return functions


def flows(functions: dict) -> list:
    found = []
    for start in sorted(functions):
        if not start.lower().startswith(DECISION):
            continue
        seen = {start}
        queue = deque([[start]])
        while queue:
            path = queue.popleft()
            record = functions[path[-1]]
            if record["reads"]:
                found.append((path, sorted(record["reads"])))
            for callee in sorted(record["calls"]):
                if callee in functions and callee not in seen:
                    seen.add(callee)
                    queue.append(path + [callee])
    return found


def scan_paths(paths: list, keys) -> tuple:
    merged = {}
    for name in paths:
        target = Path(name).resolve()
        target.relative_to(Path.cwd().resolve())
        if target.suffix != ".py" or target.stat().st_size > MAXBYTES:
            raise ValueError(f"{name} is not a python file within the size limit")
        for fname, record in scan_source(target.read_text(encoding="utf-8"), keys).items():
            slot = merged.setdefault(fname, {"reads": set(), "calls": set(), "dynamic": 0})
            slot["reads"] |= record["reads"]
            slot["calls"] |= record["calls"]
            slot["dynamic"] += record["dynamic"]
    return flows(merged), sum(record["dynamic"] for record in merged.values())


class FieldRead(Exception):
    pass


class Guarded(dict):
    def __init__(self, data, keys):
        super().__init__({k: self.wrap(v, keys) for k, v in data.items() if k not in keys})
        self.hidden = keys

    @staticmethod
    def wrap(value, keys):
        if isinstance(value, dict):
            return Guarded(value, keys)
        if isinstance(value, list):
            return [Guarded.wrap(v, keys) for v in value]
        return value

    def __getitem__(self, key):
        if key in self.hidden:
            raise FieldRead(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key in self.hidden:
            raise FieldRead(key)
        return super().get(key, default)

    def __contains__(self, key):
        if key in self.hidden:
            raise FieldRead(key)
        return super().__contains__(key)

    def pop(self, key, *rest):
        if key in self.hidden:
            raise FieldRead(key)
        return super().pop(key, *rest)

    def setdefault(self, key, default=None):
        if key in self.hidden:
            raise FieldRead(key)
        return super().setdefault(key, default)


def random_value(rng):
    pool = (None, True, 0, -1, 1.5, "", [], {"x": 1}, "é" * 3, "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(rng.randint(1, 80))), "z" * 2000)
    return copy.deepcopy(rng.choice(pool))


def mutate(value, keys, rng):
    if isinstance(value, dict):
        for key in list(value):
            value[key] = random_value(rng) if key in keys else mutate(value[key], keys, rng)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            value[index] = mutate(item, keys, rng)
    return value


def noninterference(decide, records: list, keys, trials: int, seed: int) -> dict:
    rng = random.Random(seed)
    changed = reads = failures = 0
    examples = []
    for _ in range(trials):
        base = copy.deepcopy(rng.choice(records))
        other = mutate(copy.deepcopy(base), keys, rng)
        if rng.random() < 0.5:
            other[rng.choice(sorted(keys))] = random_value(rng)
        try:
            same = json.dumps(decide(copy.deepcopy(base)), sort_keys=True) == json.dumps(decide(copy.deepcopy(other)), sort_keys=True)
        except Exception as err:
            failures += 1
            examples.append(f"error {type(err).__name__}")
            continue
        if not same:
            changed += 1
            examples.append("output changed")
        try:
            decide(Guarded(other, keys))
        except FieldRead:
            reads += 1
        except Exception:
            pass
    return {"trials": trials, "changed": changed, "reads": reads, "failures": failures, "examples": examples[:3]}


CLEAN = "def decide(rec):\n    return helper(rec['posture'])\ndef helper(x):\n    return x == 'hold'\ndef show(rec):\n    return rec['anchor']\n"
LEAKY = "def allow(rec):\n    return check(rec)\ndef check(rec):\n    return rec['tier'] == 'tierthree'\n"
ATTRIBUTE = "def gate(rec):\n    return rec.tier\n"
GETTER = "def verdict(rec):\n    return rec.get('cyberrank')\n"
PARAMETER = "def decide(rec, cyberrank):\n    return 1\n"
COMPUTED = "def decide(rec):\n    k = pick()\n    return rec[k]\n"
RECORDS = [{"posture": "hold", "note": "a", "nested": {"did": "x", "tier": "tierone"}}, {"posture": "allow", "list": [{"anchor": "q"}]}]


def decide_clean(rec):
    return {"posture": rec.get("posture", "hold"), "note": rec.get("note")}


def decide_length(rec):
    return {"posture": rec.get("posture"), "x": len(str(rec.get("anchor", ""))) > 40}


def decide_silent(rec):
    rec.get("did")
    return {"posture": rec.get("posture")}


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    expect("a clean source has no flow to credit or protected fields", not flows(scan_source(CLEAN, CREDIT)) and not flows(scan_source(CLEAN, PROTECTED)))
    expect("a reader that is not a decision function is not a flow", scan_source(CLEAN, CREDIT)["show"]["reads"] == {"anchor"})
    expect("a decision reaching a reader through a helper is found", [p for p, _ in flows(scan_source(LEAKY, PROTECTED))] == [["allow", "check"]])
    expect("an attribute read is found", bool(flows(scan_source(ATTRIBUTE, PROTECTED))))
    expect("a literal get is found", bool(flows(scan_source(GETTER, PROTECTED))))
    expect("a parameter named as a protected field is found", bool(flows(scan_source(PARAMETER, PROTECTED))))
    expect("a computed key is counted as unresolved", scan_source(COMPUTED, PROTECTED)["decide"]["dynamic"] == 1)
    clean = noninterference(decide_clean, RECORDS, CREDIT, 10000, 20261213)
    expect(f"a clean decision shows no change and no read over {clean['trials']} mutations", clean["changed"] == 0 and clean["reads"] == 0 and clean["failures"] == 0)
    leaky = noninterference(decide_length, RECORDS, CREDIT, 10000, 20261213)
    expect(f"a decision using an anchor length is caught ({leaky['changed']} changes, {leaky['reads']} reads)", leaky["changed"] > 0 and leaky["reads"] > 0)
    silent = noninterference(decide_silent, RECORDS, CREDIT, 10000, 20261213)
    expect(f"a silent read with unchanged output is caught by the guard ({silent['reads']} reads)", silent["changed"] == 0 and silent["reads"] > 0)
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory field-flow audit.")
    parser.add_argument("--scan", nargs="+")
    parser.add_argument("--fields", choices=("protected", "credit"), default="protected")
    parser.add_argument("--strictunknown", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.scan:
        print("give --scan or --selftest", file=sys.stderr)
        return 2
    try:
        found, unresolved = scan_paths(args.scan, PROTECTED if args.fields == "protected" else CREDIT)
    except (OSError, ValueError, SyntaxError, UnicodeDecodeError) as err:
        print(f"cannot scan an input: {err}", file=sys.stderr)
        return 2
    for path, keys in found:
        print("FLOW", " -> ".join(path), "reads", ", ".join(keys))
    print(f"flows {len(found)}, unresolved computed reads {unresolved}")
    return 1 if found or (args.strictunknown and unresolved) else 0


if __name__ == "__main__":
    sys.exit(main())
