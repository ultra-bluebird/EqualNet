"""Advisory cross-check of consent vocabularies between the party schema and the cosmic records template.

Design proposal. The shared vocabulary file is the single source for the consent states, the states an unestablished party
may hold, who may set each state, and the rules that make a delegate's input never count as consent. Each schema is checked
against it in both directions: nothing may be missing and nothing may be extra. The shared test vectors are then run through
each schema, and any vector that two schemas judge differently is reported as drift.
Sources. The party schema here is rebuilt from the excerpt of the project's party record that was available: its consent
object and its rule for parties whose existence is not established. Fields outside that excerpt are reduced to the minimum
needed to validate the vectors. The cosmic template was not inspected: its two allowed states for unestablished parties are
as reported, and the file is a stand-in. Pointing the tool at the real files with --party and --cosmic replaces both.
Direction. Zero drift is the aim. A state is drift when it is present in one place and absent in the other without a
declared exclusion. Nothing here decides which side is right: a divergence is reported for review.

Usage:
  python vocabularycheck.py [--vocabulary PATH] [--party PATH] [--cosmic PATH] [--selftest]
Exit codes: 0 no drift, 1 drift or a failed self-test, 2 a usage or input error.
"""
import argparse
import copy
import json
import sys
from pathlib import Path

import yaml

try:
    from jsonschema import Draft202012Validator
except ImportError:
    Draft202012Validator = None

DEFAULTVOCAB = Path(__file__).resolve().parent.parent / "schema" / "consentvocabulary.yaml"
MAXBYTES = 500_000
STATES = ["notasked", "requested", "granted", "declined", "withdrawn", "paused", "cannotbeasked", "delegatedinput"]


def party_schema(vocab=None) -> dict:
    unest = list(vocab["unestablishedallowed"]) if vocab else ["cannotbeasked", "notasked", "delegatedinput"]
    states = list(vocab["consentstates"]) if vocab else list(STATES)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object", "additionalProperties": False,
        "required": ["entryid", "existencestatus", "consent"],
        "properties": {
            "entryid": {"type": "string", "pattern": "^[a-z][a-z0-9]{2,39}$"},
            "existencestatus": {"type": "string", "minLength": 1},
            "unknowns": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "consent": {
                "type": "object", "additionalProperties": False,
                "required": ["state", "purpose", "privacyclass", "actionsallowed", "effectonstanding", "effectonassistance", "representation"],
                "properties": {
                    "state": {"enum": states}, "purpose": {"type": "string", "minLength": 1},
                    "privacyclass": {"enum": ["hostlocal", "primitivesonly", "boundedtelemetry", "hostreleased"]},
                    "actionsallowed": {"type": "array", "items": {"type": "string", "minLength": 1}},
                    "effectonstanding": {"const": "none"}, "effectonassistance": {"const": "none"},
                    "grantedby": {"enum": ["self", "selfassisted"]}, "grantedat": {"type": "string"},
                    "representation": {"type": "object", "additionalProperties": False, "required": ["kind", "delegatedinputcountsasconsent"],
                                       "properties": {"kind": {"enum": ["self", "selfassisted", "delegate", "guardianbody", "trusteegroup", "none"]},
                                                      "delegatedinputcountsasconsent": {"const": False}}},
                },
                "allOf": [
                    {"if": {"properties": {"state": {"const": "granted"}}, "required": ["state"]}, "then": {"required": ["grantedby", "grantedat"]}},
                    {"if": {"properties": {"state": {"const": "delegatedinput"}}, "required": ["state"]},
                     "then": {"properties": {"actionsallowed": {"maxItems": 0}, "representation": {"properties": {"kind": {"enum": ["delegate", "guardianbody", "trusteegroup"]}}}}}},
                    {"if": {"properties": {"state": {"enum": ["notasked", "requested", "declined", "withdrawn", "paused", "cannotbeasked"]}}, "required": ["state"]},
                     "then": {"properties": {"actionsallowed": {"maxItems": 0}}}},
                ],
            },
        },
        "allOf": [{"if": {"properties": {"existencestatus": {"const": "existing"}}, "required": ["existencestatus"]},
                   "else": {"properties": {"unknowns": {"minItems": 1}, "consent": {"properties": {"state": {"enum": unest}}}}, "required": ["unknowns"]}}],
    }


def cosmic_standin() -> dict:
    schema = copy.deepcopy(party_schema())
    schema["allOf"][0]["else"]["properties"]["consent"]["properties"]["state"]["enum"] = ["cannotbeasked", "delegatedinput"]
    return schema


def extract(schema: dict) -> dict:
    consent = schema["properties"]["consent"]
    unest = next((r["else"]["properties"]["consent"]["properties"]["state"]["enum"] for r in schema.get("allOf", []) if "else" in r), None)
    kinds, noaction, grant = None, None, None
    for rule in consent.get("allOf", []):
        state = rule["if"]["properties"]["state"]
        if state.get("const") == "delegatedinput":
            kinds = rule["then"]["properties"]["representation"]["properties"]["kind"]["enum"]
        elif state.get("const") == "granted":
            grant = rule["then"]["required"]
        elif "enum" in state:
            noaction = state["enum"]
    rep = consent["properties"]["representation"]["properties"]["delegatedinputcountsasconsent"]
    return {"states": consent["properties"]["state"]["enum"], "unestablished": unest, "kinds": kinds, "noaction": noaction, "grant": grant,
            "counts": rep.get("const"), "standing": consent["properties"]["effectonstanding"].get("const"), "assistance": consent["properties"]["effectonassistance"].get("const")}


def drift(name: str, schema: dict, vocab: dict) -> list:
    got, found = extract(schema), []

    def compare(label, have, want):
        if have is None:
            found.append(f"{name}: {label} is not defined")
            return
        for item in sorted(set(want) - set(have)):
            found.append(f"{name}: {label} is missing {item}")
        for item in sorted(set(have) - set(want)):
            found.append(f"{name}: {label} has extra {item}")

    compare("the consent states", got["states"], vocab["consentstates"])
    compare("the states allowed for an unestablished party", got["unestablished"], vocab["unestablishedallowed"])
    compare("the kinds allowed to give delegated input", got["kinds"], vocab["delegatedinputkinds"])
    compare("the states that allow no actions", got["noaction"], [s for s in vocab["consentstates"] if s not in vocab["actionsallowedonlyin"] and s != "delegatedinput"])
    compare("the fields a grant requires", got["grant"], vocab["grantedrequires"])
    for label, have, want in (("delegated input counts as consent", got["counts"], vocab["delegatedinputcountsasconsent"]), ("effect on standing", got["standing"], vocab["effectonstanding"]), ("effect on assistance", got["assistance"], vocab["effectonassistance"])):
        if have != want:
            found.append(f"{name}: {label} is {have!r} and the vocabulary says {want!r}")
    return found


def judge(schema: dict, vectors: list) -> list:
    validator = Draft202012Validator(schema)
    return [validator.is_valid(v["record"]) for v in vectors]


def cross_validate(a: dict, b: dict, vectors: list) -> list:
    if Draft202012Validator is None:
        raise RuntimeError("jsonschema is not installed")
    ja, jb = judge(a, vectors), judge(b, vectors)
    return [v["name"] for v, x, y in zip(vectors, ja, jb) if x != y]


def load(path: Path):
    if path.stat().st_size > MAXBYTES:
        raise ValueError(f"{path} is too large")
    text = path.read_text(encoding="utf-8")
    return json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    vocab = load(DEFAULTVOCAB)
    party, cosmic = party_schema(), cosmic_standin()
    expect("the party schema rebuilt from the excerpt has zero drift against the vocabulary", drift("party", party, vocab) == [])
    found = drift("cosmic", cosmic, vocab)
    expect("the cosmic stand-in drifts in exactly one place: it lacks notasked for an unestablished party", found == ["cosmic: the states allowed for an unestablished party is missing notasked"])
    aligned = party_schema(vocab)
    expect("a schema generated from the vocabulary has zero drift", drift("generated", aligned, vocab) == [])
    broken = party_schema()
    broken["properties"]["consent"]["properties"]["state"]["enum"] = [s for s in STATES if s != "paused"] + ["maybe"]
    expect("a missing state and an extra state are both reported", {"party: the consent states is missing paused", "party: the consent states has extra maybe"} <= set(drift("party", broken, vocab)))
    lax = party_schema()
    lax["properties"]["consent"]["properties"]["representation"]["properties"]["delegatedinputcountsasconsent"] = {"type": "boolean"}
    expect("a schema that lets delegated input count as consent is reported", any("counts as consent" in d for d in drift("party", lax, vocab)))
    expect("a vocabulary that gives trustees only delegatedinput is kept", vocab["settableby"]["trustee"] == ["delegatedinput"] and not set(vocab["settableby"]["trustee"]) & set(vocab["settableby"]["party"]))
    expect("every state is settable by someone and no state by two kinds of actor", sorted(sum(vocab["settableby"].values(), [])) == sorted(vocab["consentstates"]))
    if Draft202012Validator is None:
        print("skipped the vector checks because jsonschema is not installed")
    else:
        vectors = vocab["vectors"]
        expect("every shared vector gets the expected verdict from the party schema", judge(party, vectors) == [v["valid"] for v in vectors])
        expect("a schema generated from the vocabulary gives the same verdicts, so cross-validation in both directions shows zero drift", cross_validate(party, aligned, vectors) == [] and cross_validate(aligned, party, vectors) == [])
        split = cross_validate(party, cosmic, vectors)
        expect("the cosmic stand-in disagrees on the unestablished party that was not yet asked, in both directions", split == ["unestablished party not yet asked"] and cross_validate(cosmic, party, vectors) == split)
        expect("the vectors cover every consent state at least once", {v["record"]["consent"]["state"] for v in vectors} == set(STATES))
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory consent vocabulary cross-check.")
    parser.add_argument("--vocabulary", default=str(DEFAULTVOCAB))
    parser.add_argument("--party")
    parser.add_argument("--cosmic")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        vocab = load(Path(args.vocabulary))
        schemas = {"party": load(Path(args.party)) if args.party else party_schema(), "cosmic": load(Path(args.cosmic)) if args.cosmic else cosmic_standin()}
        found = [d for n, s in schemas.items() for d in drift(n, s, vocab)]
        if Draft202012Validator is not None:
            found += [f"vector judged differently by the two schemas: {n}" for n in cross_validate(schemas["party"], schemas["cosmic"], vocab["vectors"])]
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    print("\n".join(found) if found else "zero drift")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
