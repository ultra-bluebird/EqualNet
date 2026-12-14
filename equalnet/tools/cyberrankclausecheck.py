"""Advisory checker for the CyberRank protection clause and definitions record.

Design proposal. It checks structure and wording rules only. It cannot show that any wording is
accepted, fair or true, and it never measures or verifies any tier, stability or lifetime. Nothing
here changes any tier, access or assistance, and unresolved items stay unresolved.

What it checks
  schema       the record against equalnet/schema/cyberrankclause.json (JSON Schema 2020-12);
  structure    every tier present once, tier four named once per scheme, tier status labels as ruled,
               and a decision table with every tier and every access consequence set to none;
  wording      a lint over the descriptive text fields. A sentence is refused when it uses rank, score,
               eligibility, priority, reward or similar language without a negation, when a negation is
               qualified by but, except, unless, although or however, or when it uses earning language
               without naming the private vocabulary.
The lint is a screen on words, not a proof. Host review of the wording stays required.

Usage:
  python cyberrankclausecheck.py [--file PATH] [--schema PATH]
  python cyberrankclausecheck.py --selftest
Exit codes: 0 no problems, 1 problems found or a self-test failed, 2 a usage or input error.
"""
import argparse
import copy
import json
import re
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

DEFAULTFILE = "equalnet/examples/cyberrankclauses.yaml"
DEFAULTSCHEMA = "equalnet/schema/cyberrankclause.json"
MAXBYTES = 200_000
TIERSTATUS = {"tierone": "stakeholder", "tiertwo": "stakeholder", "tierthree": "augmentedcitizen", "tierfour": "augmentedcitizen", "tierfive": "cyborg"}
SCHEMES = ("addendum", "framework", "selfdescription", "integrationholder")
CONSEQUENCES = frozenset({"equalaccess", "ordinaryassistance", "privacy", "eligibility", "priority", "ranking", "publicregistry", "identitycredential", "automateddecision", "disclosurerequirement"})

BANNED = re.compile(r"\b(rank\w*|scor\w*|eligib\w*|qualif\w*|priorit\w*|privileg\w*|unlock\w*|entitl\w*|worth\w*|superior|inferior|reward\w*|upgrad\w*|downgrad\w*|promot\w*|demot\w*)\b", re.I)
NEGATION = re.compile(r"\b(no|not|never|neither|nor|without|cannot|none)\b|n't", re.I)
QUALIFIER = re.compile(r"\b(but|except|unless|although|however)\b", re.I)
EARNING = re.compile(r"\bearn\w*", re.I)


def lint_text(text: str) -> list:
    problems = []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        banned = BANNED.findall(sentence)
        if banned and not NEGATION.search(sentence):
            problems.append(f"affirmative use of {sorted(set(w.lower() for w in banned))}: {sentence[:80]}")
        elif banned and QUALIFIER.search(sentence):
            problems.append(f"a negation qualified by a contrast word: {sentence[:80]}")
        if EARNING.search(sentence) and "private" not in sentence.lower():
            problems.append(f"earning language without the private vocabulary scope: {sentence[:80]}")
    return problems


def wording_fields(doc: dict):
    yield "clause.text", doc["clause"]["text"]
    yield "vocabularyhedge", doc["vocabularyhedge"]
    for record in doc["tiers"]:
        yield f"tiers.{record['tier']}.meaning", record["meaning"]
    yield "activelifetime.constant", doc["activelifetime"]["constant"]
    for item in doc["wordings"]:
        yield f"wordings.{item['wordingid']}.proposal", item["proposal"]


def structure_problems(doc: dict) -> list:
    problems = []
    expected = {("tierone", None), ("tiertwo", None), ("tierthree", None), ("tierfive", None)} | {("tierfour", s) for s in SCHEMES}
    got = [(r["tier"], r.get("scheme")) for r in doc["tiers"]]
    for key in expected - set(got):
        problems.append(f"missing tier record {key}")
    for key in set(got) - expected:
        problems.append(f"unexpected tier record {key}")
    if len(got) != len(set(got)):
        problems.append("a tier record is repeated")
    for record in doc["tiers"]:
        if TIERSTATUS[record["tier"]] != record["status"]:
            problems.append(f"{record['tier']} must carry the status {TIERSTATUS[record['tier']]}")
    if set(doc["accessconsequences"]) != CONSEQUENCES:
        problems.append("the access consequence list is not the full set")
    for tier in TIERSTATUS:
        for name in CONSEQUENCES:
            if doc["decisiontable"].get(tier, {}).get(name) != "none":
                problems.append(f"decision table entry {tier} {name} is not none")
    return problems


def check(doc, schema: dict) -> list:
    errors = sorted(Draft202012Validator(schema).iter_errors(doc), key=lambda e: list(map(str, e.path)))
    problems = [f"schema {'/'.join(map(str, e.path)) or 'top'}: {e.message[:120]}" for e in errors[:25]]
    if problems:
        return problems
    problems += structure_problems(doc)
    for name, text in wording_fields(doc):
        problems += [f"wording {name}: {p}" for p in lint_text(text)]
    return problems


def load(path: str):
    target = Path(path)
    if target.stat().st_size > MAXBYTES:
        raise ValueError(f"{path} is too large")
    return yaml.safe_load(target.read_text(encoding="utf-8"))


def selftest(doc: dict, schema: dict) -> int:
    failed = 0

    def expect(label, problems, refused):
        nonlocal failed
        ok = bool(problems) == refused
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    expect("the supplied record has no problems", check(doc, schema), False)
    for label, text, refused in (
        ("refuse a statement that tiers rank above others", "Tier three holders rank above tier two.", True),
        ("refuse eligibility for faster service", "Tier four is eligible for faster service.", True),
        ("refuse priority for higher tiers", "Higher tiers receive priority.", True),
        ("refuse a negation qualified by but", "A tier is never a rank but unlocks a review.", True),
        ("refuse earning language with no private scope", "Tiers are earned through contribution.", True),
        ("accept a plain negation", "CyberRank is not a rank, score or eligibility test.", False),
        ("accept earning language inside the private scope", "Tiers are earned only within the private agreement vocabulary.", False),
        ("accept the no-downgrade clause", "An attained tier is never downgraded by pause, inactivity, refusal or withdrawal.", False),
    ):
        expect(label, lint_text(text), refused)

    def mutate(label, change):
        copy_doc = copy.deepcopy(doc)
        change(copy_doc)
        expect(label, check(copy_doc, schema), True)

    mutate("refuse a tier four record with no scheme", lambda d: d["tiers"][3].pop("scheme"))
    mutate("refuse a tier four scheme repeated", lambda d: d["tiers"][4].update(scheme="addendum"))
    mutate("refuse a decision table entry that is not none", lambda d: d["decisiontable"]["tiertwo"].update(priority="granted"))
    mutate("refuse a missing tier in the decision table", lambda d: d["decisiontable"].pop("tierfive"))
    mutate("refuse a recorded active lifetime unit", lambda d: d["activelifetime"].update(unit="hours"))
    mutate("refuse recorded active lifetime values", lambda d: d["activelifetime"].update(valuesrecorded=True))
    mutate("refuse a pause that ends the agreement", lambda d: d["activelifetime"]["pause"].update(endsagreement=True))
    mutate("refuse a pause that changes the tier", lambda d: d["activelifetime"]["pause"].update(changestier=True))
    mutate("refuse inactivation treated as acceptable", lambda d: d["tiers"][0]["agreementinactivation"].update(continuityimpact="acceptable"))
    mutate("refuse inactivation enforced by the project", lambda d: d["tiers"][1]["agreementinactivation"].update(projectenforced=True))
    mutate("refuse reduced baseline protections", lambda d: d["tiers"][0].update(baselineprotections="partial"))
    mutate("refuse a tier access consequence", lambda d: d["tiers"][2].update(accessconsequence="priority"))
    mutate("refuse required disclosure", lambda d: d["tiers"][4].update(disclosurerequired=True))
    mutate("refuse ranking language in a tier meaning", lambda d: d["tiers"][2].update(meaning="This label ranks above the stakeholder labels."))
    mutate("refuse a wrong tier status", lambda d: d["tiers"][7].update(status="stakeholder"))
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory checker for the CyberRank protection clause record.")
    parser.add_argument("--file", default=DEFAULTFILE)
    parser.add_argument("--schema", default=DEFAULTSCHEMA)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        schema = json.loads(Path(args.schema).read_text(encoding="utf-8"))
        doc = load(args.file)
    except (OSError, ValueError, yaml.YAMLError) as err:
        print(f"cannot read an input: {err}", file=sys.stderr)
        return 2
    if args.selftest:
        return selftest(doc, schema)
    problems = check(doc, schema)
    for problem in problems:
        print("FAIL", problem)
    print("problems", len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
