import copy
import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

BLOCKED = {"authority", "rank", "controls", "owns", "tier", "score"}


def blocked(obj, path=""):
    hits = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in BLOCKED:
                hits.append(path + "/" + str(key))
            hits.extend(blocked(value, path + "/" + str(key)))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            hits.extend(blocked(value, path + "/" + str(i)))
    return hits


def check(validator, graph):
    errs = [e.message for e in validator.iter_errors(graph)]
    if errs:
        return errs
    errs.extend("blocked field " + h for h in blocked(graph))
    ids = [n["entryid"] for n in graph["nodes"]]
    if len(set(ids)) != len(ids):
        errs.append("duplicate node")
    roles = [n["role"] for n in graph["nodes"]]
    if "host" not in roles:
        errs.append("graph needs a host node")
    edgeids = [e["edgeid"] for e in graph["edges"]]
    if len(set(edgeids)) != len(edgeids):
        errs.append("duplicate edge")
    pairs = set()
    for edge in graph["edges"]:
        ends = set(edge["between"])
        if not ends <= set(ids):
            errs.append(edge["edgeid"] + " endpoint is not a node")
        if not set(edge["consent"]["consentby"]) <= set(ids):
            errs.append(edge["edgeid"] + " consentby is not a node")
        key = (frozenset(ends), edge["relation"])
        if key in pairs:
            errs.append(edge["edgeid"] + " repeats a relation between the same pair")
        pairs.add(key)
    return errs


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    schema = json.loads((root / "schema" / "hostcompanion.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    graph = yaml.safe_load((root / "examples" / "hostcompanion.yaml").read_text(encoding="utf-8"))
    problems = 0
    errs = check(validator, graph)
    problems += bool(errs)
    print(("FAIL " if errs else "pass ") + "example graph", errs)
    print("consent states", [e["consent"]["state"] for e in graph["edges"]])

    def mutate(name, fn):
        nonlocal problems
        copy_ = copy.deepcopy(graph)
        fn(copy_)
        rejected = bool(check(validator, copy_))
        problems += not rejected
        print(("pass " if rejected else "FAIL ") + name)

    mutate("withdrawn edge with active data flow rejected",
           lambda g: g["edges"][2]["consent"].update(dataflows=[{"item": "x", "privacyclass": "hostlocal"}]))
    mutate("granted consent without scope rejected",
           lambda g: g["edges"][0]["consent"].update(scope=[]))
    mutate("granted consent without purpose rejected",
           lambda g: g["edges"][0]["consent"].update(purpose=""))
    mutate("irrevocable consent rejected",
           lambda g: g["edges"][0]["consent"].update(revocable=False))
    mutate("standing effect of withdrawal rejected",
           lambda g: g["edges"][2].update(standingeffect="reduced"))
    mutate("assistance effect rejected",
           lambda g: g["edges"][1].update(assistanceeffect="reduced"))
    mutate("authority field rejected",
           lambda g: g["edges"][0].update(authority="companion"))
    mutate("consentby outside the graph rejected",
           lambda g: g["edges"][0]["consent"].update(consentby=["stranger"]))
    mutate("edge endpoint outside the graph rejected",
           lambda g: g["edges"][1].update(between=["humanhost", "missingnode"]))
    mutate("real system control claim rejected",
           lambda g: g.update(claimsrealsystemcontrol=True))
    mutate("floor change policy other than tightening rejected",
           lambda g: g.update(floorchangepolicy="reset"))
    mutate("graph without a host rejected",
           lambda g: g["nodes"].__setitem__(0, {"entryid": "humanhost", "role": "other"}))
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
