"""Advisory remote-path analysis: reachability on a declared graph, a GATT surface diff, and a TOML lint.

Design proposal. Nothing here touches a device, a radio or a network. It reads three files the host supplies and
reports what they imply. The wording matters: finding no path on a declared graph shows only that the declaration has
none. Evidence about a real system needs a real graph, a real GATT table and a capture, and a clean diff between what
was declared and what was observed.
Graph file: nodes (id to kind and, for remote nodes, a uuid) and edges (pairs of ids). Kinds: remote, local, parser,
dispatcher, actuator, storage, display. A kind outside that list makes the verdict inconclusive.
GATT file: a list of attributes with handle, uuid and properties. Observed file: a list of operations with the
characteristic uuid and the operation, as summarized by the host from a capture; the capture format is not parsed here.
Diff. Undeclared writable attributes (writable in the table but not declared) and observed writes to undeclared
attributes are findings. Declared attributes missing from the table are findings too. Declared but never exercised
attributes are information only.
Config lint. A configuration is read with the Python tomllib parser, which refuses a table header such as [bc i]
because a bare key cannot contain a space.

Usage:
  python remotepathcheck.py [--graph PATH] [--gatt PATH] [--observed PATH] [--config PATH] [--selftest]
Exit codes: 0 no finding, 1 a finding or a failed self-test, 2 a usage or input error.
"""
import argparse
import sys
from collections import deque
from pathlib import Path

import yaml

try:
    import tomllib
except ImportError:
    tomllib = None

KNOWN = {"remote", "local", "parser", "dispatcher", "actuator", "storage", "display"}
WRITES = {"write", "write-without-response", "signed-write"}
MAXBYTES = 500_000


def analyze(graph) -> dict:
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), dict) or not graph["nodes"] or not isinstance(graph.get("edges"), list):
        raise ValueError("the graph needs a non-empty nodes mapping and an edges list")
    nodes = graph["nodes"]
    for name, node in nodes.items():
        if not isinstance(name, str) or not isinstance(node, dict) or not isinstance(node.get("kind"), str):
            raise ValueError("every node needs a text id and a kind")
    adjacency = {name: [] for name in nodes}
    for edge in graph["edges"]:
        if not (isinstance(edge, list) and len(edge) == 2 and all(e in nodes for e in edge)):
            raise ValueError(f"an edge must join two declared nodes: {edge!r}")
        adjacency[edge[0]].append(edge[1])
    unknown = sorted(n for n, v in nodes.items() if v["kind"] not in KNOWN)
    remotes = sorted(n for n, v in nodes.items() if v["kind"] == "remote")
    sinks = {n for n, v in nodes.items() if v["kind"] == "actuator"}
    paths = []
    for source in remotes:
        seen, queue = {source: None}, deque([source])
        while queue:
            at = queue.popleft()
            if at in sinks:
                route = []
                while at is not None:
                    route.append(at)
                    at = seen[at]
                paths.append(list(reversed(route)))
                continue
            for nxt in adjacency[at]:
                if nxt not in seen:
                    seen[nxt] = at
                    queue.append(nxt)
    if paths:
        verdict = "path found"
    elif unknown or not remotes or not sinks:
        verdict = "inconclusive"
    else:
        verdict = "no path on the declared graph"
    return {"verdict": verdict, "paths": paths, "unknown_kinds": unknown, "remotes": remotes, "actuators": sorted(sinks)}


def writable(gatt) -> set:
    if not isinstance(gatt, list):
        raise ValueError("the GATT table must be a list")
    out = set()
    for attr in gatt:
        if not isinstance(attr, dict) or not isinstance(attr.get("uuid"), str) or not isinstance(attr.get("properties"), list):
            raise ValueError("every GATT attribute needs a uuid and a properties list")
        if WRITES & set(attr["properties"]):
            out.add(attr["uuid"].lower())
    return out


def diff(graph, gatt, observed) -> dict:
    declared = {v["uuid"].lower() for v in graph["nodes"].values() if v.get("kind") == "remote" and isinstance(v.get("uuid"), str)}
    table = {a["uuid"].lower() for a in gatt}
    table_writable = writable(gatt)
    if not isinstance(observed, list) or not all(isinstance(o, dict) and isinstance(o.get("characteristic"), str) and isinstance(o.get("operation"), str) for o in observed):
        raise ValueError("observed must be a list of operations with a characteristic and an operation")
    observed_writes = {o["characteristic"].lower() for o in observed if o["operation"] in WRITES}
    findings = {
        "undeclared writable": sorted(table_writable - declared),
        "declared but missing from the table": sorted(declared - table),
        "observed writes to undeclared attributes": sorted(observed_writes - declared),
    }
    return {"findings": findings, "unexercised": sorted(declared - observed_writes), "clean": not any(findings.values())}


def lint_toml(source: str) -> tuple:
    if tomllib is None:
        raise RuntimeError("tomllib is not available in this Python")
    try:
        tomllib.loads(source)
    except tomllib.TOMLDecodeError as err:
        return False, str(err)
    return True, "valid TOML"


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    nodes = {"link": {"kind": "remote", "uuid": "AAAA"}, "decode": {"kind": "parser"}, "dispatch": {"kind": "dispatcher"}, "motor": {"kind": "actuator"}, "log": {"kind": "storage"}}
    reach = analyze({"nodes": nodes, "edges": [["link", "decode"], ["decode", "dispatch"], ["dispatch", "motor"]]})
    expect("a remote-to-actuator path is found with its route", reach["verdict"] == "path found" and reach["paths"] == [["link", "decode", "dispatch", "motor"]])
    clean = analyze({"nodes": nodes, "edges": [["link", "decode"], ["decode", "log"]]})
    expect("no path on the declared graph is stated as that and nothing more", clean["verdict"] == "no path on the declared graph")
    expect("an unknown node kind makes the verdict inconclusive", analyze({"nodes": {**nodes, "mystery": {"kind": "radio"}}, "edges": [["link", "decode"]]})["verdict"] == "inconclusive")
    expect("a graph with no remote node is inconclusive", analyze({"nodes": {"motor": {"kind": "actuator"}}, "edges": []})["verdict"] == "inconclusive")
    expect("a dangling edge and a malformed graph are refused", all(_raises(lambda g=g: analyze(g)) for g in ({"nodes": nodes, "edges": [["link", "ghost"]]}, {"nodes": {}, "edges": []}, "text")))
    gatt = [{"handle": 1, "uuid": "aaaa", "properties": ["read", "write"]}, {"handle": 2, "uuid": "BBBB", "properties": ["notify"]}]
    graph = {"nodes": nodes, "edges": []}
    result = diff(graph, gatt, [{"characteristic": "AAAA", "operation": "write"}])
    expect("a matching declaration, table and capture give a clean diff", result["clean"] and result["unexercised"] == [])
    extra = diff(graph, gatt + [{"handle": 3, "uuid": "cccc", "properties": ["write-without-response"]}], [{"characteristic": "cccc", "operation": "write"}])
    expect("an undeclared writable attribute and an observed write to it are findings", extra["findings"]["undeclared writable"] == ["cccc"] and extra["findings"]["observed writes to undeclared attributes"] == ["cccc"] and not extra["clean"])
    missing = diff(graph, [], [])
    expect("a declared attribute missing from the table is a finding", missing["findings"]["declared but missing from the table"] == ["aaaa"])
    expect("a notify-only attribute is not a write surface", writable(gatt) == {"aaaa"})
    expect("malformed tables and captures are refused", _raises(lambda: writable([{"uuid": 1}])) and _raises(lambda: diff(graph, gatt, "x")))
    if tomllib is None:
        print("skipped the TOML checks because tomllib is not available")
    else:
        bad_ok, bad_msg = lint_toml("[bc i]\nenabled = false\n")
        good_ok, _ = lint_toml("[bci]\nenabled = false\n")
        expect("the header [bc i] is refused and [bci] is accepted", not bad_ok and good_ok)
        print("tomllib message for [bc i]: " + bad_msg)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def readyaml(path: str):
    p = Path(path)
    if p.stat().st_size > MAXBYTES:
        raise ValueError(f"{path} is too large")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory remote-path analysis.")
    for name in ("graph", "gatt", "observed", "config"):
        parser.add_argument("--" + name)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not (args.graph or args.config):
        parser.print_help()
        return 2
    finding = False
    try:
        if args.graph:
            graph = readyaml(args.graph)
            result = analyze(graph)
            print(f"verdict: {result['verdict']}; remote nodes {result['remotes']}; actuators {result['actuators']}; unknown kinds {result['unknown_kinds']}")
            for route in result["paths"]:
                print("path: " + " -> ".join(route))
            finding |= result["verdict"] != "no path on the declared graph"
            if args.gatt and args.observed:
                d = diff(graph, readyaml(args.gatt), readyaml(args.observed))
                for kind, items in d["findings"].items():
                    print(f"{kind}: {items or 'none'}")
                print(f"declared but not exercised in the capture: {d['unexercised'] or 'none'}")
                finding |= not d["clean"]
        if args.config:
            ok, message = lint_toml(Path(args.config).read_text(encoding="utf-8"))
            print(f"config: {message}")
            finding |= not ok
    except (OSError, yaml.YAMLError, ValueError, RuntimeError) as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    return 1 if finding else 0


if __name__ == "__main__":
    sys.exit(main())
