import json
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

CORE = ("entryid", "kind", "label", "existencestatus", "selfdescription", "needs",
        "context", "communication", "embodiment", "relations", "claims",
        "privacyclass", "unresolved", "consentscope")
REQUIRED = ("entryid", "kind", "label", "existencestatus")
IDPATTERN = re.compile(r"^[a-z][a-z0-9]{2,39}$")
LISTFIELDS = ("needs", "communication", "unresolved")
TEXTFIELDS = ("label", "selfdescription", "context", "embodiment")


def loadyaml(path):
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def findforbidden(obj, forbidden, path=""):
    hits = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            where = path + "/" + str(key)
            if str(key).lower() in forbidden:
                hits.append(where)
            hits.extend(findforbidden(value, forbidden, where))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            hits.extend(findforbidden(value, forbidden, path + "/" + str(index)))
    return hits


def validateentry(entry, vocab):
    errors = []
    if not isinstance(entry, dict):
        return ["entry is not a mapping"]
    for hit in findforbidden(entry, set(vocab["forbiddenfields"])):
        errors.append("ranking field not allowed at " + hit)
    for key in entry:
        if key not in CORE and str(key).lower() not in vocab["forbiddenfields"]:
            errors.append("unknown field " + str(key))
    for key in REQUIRED:
        if key not in entry:
            errors.append("missing required field " + key)
    if errors:
        return errors
    if not isinstance(entry["entryid"], str) or not IDPATTERN.match(entry["entryid"]):
        errors.append("entryid must be lowercase letters and digits, 3 to 40 characters")
    if entry["kind"] not in vocab["lifeformkinds"]:
        errors.append("kind not in vocabulary")
    if entry["existencestatus"] not in vocab["existencestatus"]:
        errors.append("existencestatus not in vocabulary")
    for key in TEXTFIELDS:
        if key in entry and (not isinstance(entry[key], str) or not entry[key].strip()):
            errors.append(key + " must be non-empty text")
    for key in LISTFIELDS:
        if key in entry:
            value = entry[key]
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                errors.append(key + " must be a list of non-empty text")
    if "privacyclass" in entry and entry["privacyclass"] not in vocab["privacyclasses"]:
        errors.append("privacyclass not in vocabulary")
    for item in entry.get("relations", []) if isinstance(entry.get("relations", []), list) else []:
        if not (isinstance(item, dict) and set(item) == {"target", "relation"}):
            errors.append("relation needs exactly target and relation")
    if "relations" in entry and not isinstance(entry["relations"], list):
        errors.append("relations must be a list")
    claims = entry.get("claims", [])
    if not isinstance(claims, list):
        errors.append("claims must be a list")
    else:
        for item in claims:
            ok = isinstance(item, dict) and set(item) == {"text", "claimclass"}
            if not ok or not isinstance(item["text"], str) or not item["text"].strip():
                errors.append("claim needs text and claimclass")
            elif item["claimclass"] not in vocab["claimclasses"]:
                errors.append("claimclass not in vocabulary")
    if "consentscope" in entry:
        scope = entry["consentscope"]
        good = (isinstance(scope, dict) and set(scope) == {"purpose", "retentiondays", "revocable"}
                and isinstance(scope["purpose"], str) and scope["purpose"].strip()
                and isinstance(scope["retentiondays"], int) and not isinstance(scope["retentiondays"], bool)
                and scope["retentiondays"] >= 0 and scope["revocable"] is True)
        if not good:
            errors.append("consentscope needs purpose, retentiondays >= 0, and revocable true")
    return errors


def cohenkappa(first, second):
    if len(first) != len(second) or not first:
        raise ValueError("annotations must be non-empty and equal in length")
    count = len(first)
    labels = set(first) | set(second)
    observed = sum(a == b for a, b in zip(first, second)) / count
    expected = sum((first.count(x) / count) * (second.count(x) / count) for x in labels)
    if expected == 1.0:
        return 1.0 if observed == 1.0 else 0.0
    return (observed - expected) / (1.0 - expected)


def selftest(vocab):
    base = {"entryid": "testbeing", "kind": "species", "label": "Test", "existencestatus": "hypothetical"}
    cases = [
        ("valid minimal entry", base, True),
        ("ranking field rejected", dict(base, rank=1), False),
        ("nested ranking field rejected", dict(base, claims=[{"text": "x", "claimclass": "design", "score": 3}]), False),
        ("missing label rejected", {k: v for k, v in base.items() if k != "label"}, False),
        ("bad claim class rejected", dict(base, claims=[{"text": "x", "claimclass": "opinion"}]), False),
        ("irrevocable consent rejected", dict(base, consentscope={"purpose": "a", "retentiondays": 0, "revocable": False}), False),
        ("symbol in entryid rejected", dict(base, entryid="bad-id"), False),
    ]
    failures = 0
    for name, entry, expect in cases:
        got = not validateentry(entry, vocab)
        failures += got != expect
        print(("pass " if got == expect else "FAIL ") + name)
    kappa = cohenkappa([1, 1, 0, 0], [1, 0, 0, 0])
    good = abs(kappa - 0.5) < 1e-12
    failures += not good
    print(("pass " if good else "FAIL ") + "kappa worked example equals 0.5")
    return failures


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    vocab = loadyaml(root / "vocabulary" / "standing.yaml")
    corpus = loadyaml(root / "examples" / "coveragecorpus.yaml")
    schema = json.loads((root / "schema" / "lifeformentry.json").read_text(encoding="utf-8"))
    problems = 0
    problems += selftest(vocab)
    if tuple(schema["properties"]) != CORE:
        print("FAIL schema fields differ from validator fields")
        problems += 1
    print("core field count", len(CORE), "required", len(REQUIRED))
    seen = set()
    kinds = Counter()
    statuses = Counter()
    optional = Counter()
    for entry in corpus:
        errs = validateentry(entry, vocab)
        if entry.get("entryid") in seen:
            errs.append("duplicate entryid")
        seen.add(entry.get("entryid"))
        if errs:
            problems += 1
            print("FAIL", entry.get("entryid"), errs)
        kinds[entry.get("kind")] += 1
        statuses[entry.get("existencestatus")] += 1
        for key in CORE:
            if key not in REQUIRED and key in entry:
                optional[key] += 1
    for entry in corpus:
        for rel in entry.get("relations", []):
            if rel["target"] not in seen:
                problems += 1
                print("FAIL unresolved relation target", rel["target"])
    print("entries", len(corpus), "kinds", dict(kinds))
    print("statuses", dict(statuses))
    print("optional field use", dict(optional))
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
