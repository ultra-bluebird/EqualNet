import copy
import random
import re
import sys
from pathlib import Path

import yaml

PERSONALFIELDS = {"privateidentity", "communicationpreferences", "continuityneeds", "privacyboundaries", "noninterferenceconcerns"}
LEAKY = [r"\b(top|higher|lower|bottom|highest|lowest)[- ]?(tier|rank|ranked)\b", r"\btier\s*\d\b", r"\branked\b", r"\bmore trusted\b"]


def isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def comparefloors(old, new):
    results = {}
    newnum = {d["dimension"]: d for d in new.get("numeric", [])}
    for d in old["numeric"]:
        name = d["dimension"]
        cur = newnum.get(name)
        if cur is None:
            results[name] = "rejected: dimension dropped"
        elif cur["direction"] != d["direction"]:
            results[name] = "rejected: direction changed"
        elif cur["unit"] != d["unit"]:
            results[name] = "unresolved: unit differs"
        elif not isnum(cur["value"]):
            results[name] = "unresolved: value unknown"
        elif d["direction"] == "higherbetter":
            results[name] = "ok" if cur["value"] >= d["value"] else "rejected: weaker"
        else:
            results[name] = "ok" if cur["value"] <= d["value"] else "rejected: weaker"
    missing = set(old["required"]) - set(new.get("required", []))
    for item in sorted(missing):
        results["required:" + item] = "rejected: protection removed"
    if any(v.startswith("rejected") for v in results.values()):
        overall = "rejected"
    elif any(v.startswith("unresolved") for v in results.values()):
        overall = "unresolved"
    else:
        overall = "accepted"
    return overall, results


def checkstores(stores, flows):
    errs = []
    byid = {s["storeid"]: s for s in stores}
    for s in stores:
        if s["layer"] == "personal" and s["privacyclass"] != "hostlocal":
            errs.append(s["storeid"] + " personal store must be hostlocal")
        if s["layer"] == "governance":
            bad = PERSONALFIELDS & set(s["fields"])
            if bad or "subjectref" in s["fields"]:
                errs.append(s["storeid"] + " governance store holds personal or linking fields")
    for f in flows:
        src, dst = byid.get(f["source"]), byid.get(f["target"])
        if src is None or dst is None:
            errs.append("flow endpoint unknown")
            continue
        if src["layer"] == "personal":
            if dst["layer"] == "governance":
                errs.append("personal data flows into a governance store")
            if not f.get("hostapproved"):
                errs.append("personal data leaves a store without host approval")
        if f.get("retentiondays", 0) < 0:
            errs.append("negative retention")
    return errs


def retrieve(records, layer):
    if layer not in ("personal", "governance"):
        raise ValueError("a layer must be named")
    out = [r for r in records if r["layer"] == layer]
    if any(r["layer"] != layer for r in out):
        raise ValueError("mixed layers")
    return out


def groupshare(groups):
    shares = {}
    for name, counts in groups.items():
        size = sum(counts.values())
        shares[name] = (size, max(counts.values()) / size if size else 0.0)
    return shares


def atrisk(groups, threshold=0.9):
    shares = groupshare(groups)
    total = sum(s for s, _ in shares.values())
    risky = sum(s for s, share in shares.values() if share >= threshold)
    return risky / total


def suppress(groups, k):
    kept, pooled = {}, {}
    for name, counts in groups.items():
        if sum(counts.values()) >= k:
            kept[name] = dict(counts)
        else:
            for tier, n in counts.items():
                pooled[tier] = pooled.get(tier, 0) + n
    if pooled:
        kept["pooled"] = pooled
    return kept


def sizesonlyrisk(groups, threshold=0.9):
    totals = {}
    for counts in groups.values():
        for tier, n in counts.items():
            totals[tier] = totals.get(tier, 0) + n
    prior = max(totals.values()) / sum(totals.values())
    return 1.0 if prior >= threshold else 0.0


def differencing(before, after):
    found = []
    for name in after:
        old = before.get(name, {})
        diff = {t: after[name].get(t, 0) - old.get(t, 0) for t in after[name]}
        if sum(diff.values()) == 1 and sorted(diff.values()) == sorted([0] * (len(diff) - 1) + [1]):
            found.append((name, [t for t, v in diff.items() if v == 1][0]))
    return found


def phrasing(text):
    return [p for p in LEAKY if re.search(p, text, re.I)]


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    data = yaml.safe_load((root / "examples" / "continuityfloors.yaml").read_text(encoding="utf-8"))
    lay = yaml.safe_load((root / "examples" / "layerseparation.yaml").read_text(encoding="utf-8"))
    problems = 0
    for change in data["changes"]:
        overall, detail = comparefloors(data["floors"], change)
        ok = overall == change["expect"]
        problems += not ok
        flagged = {k: v for k, v in detail.items() if v != "ok"}
        print(("pass " if ok else "FAIL ") + change["name"], overall, flagged)
    errs = checkstores(lay["stores"], lay["flows"])
    problems += bool(errs)
    print(("FAIL " if errs else "pass ") + "layer separation as declared", errs)

    def storecase(name, fn):
        nonlocal problems
        stores, flows = copy.deepcopy(lay["stores"]), copy.deepcopy(lay["flows"])
        fn(stores, flows)
        rejected = bool(checkstores(stores, flows))
        problems += not rejected
        print(("pass " if rejected else "FAIL ") + name)

    storecase("personal store exposed beyond host rejected", lambda s, f: s[0].update(privacyclass="hostreleased"))
    storecase("personal field in governance store rejected", lambda s, f: s[2]["fields"].append("privateidentity"))
    storecase("linking field in governance store rejected", lambda s, f: s[2]["fields"].append("subjectref"))
    storecase("personal to governance flow rejected", lambda s, f: f.append({"source": "personalprefs", "target": "governancerules", "purpose": "x", "hostapproved": True, "retentiondays": 0}))
    storecase("unapproved flow out of a personal store rejected", lambda s, f: f.append({"source": "personalidentity", "target": "personalprefs", "purpose": "x", "hostapproved": False, "retentiondays": 0}))
    mine = retrieve(lay["records"], "personal")
    ok = {r["recordid"] for r in mine} == {"r1", "r4"}
    problems += not ok
    print(("pass " if ok else "FAIL ") + "retrieval returns one layer only")
    try:
        retrieve(lay["records"], "everything")
        rejected = False
    except ValueError:
        rejected = True
    problems += not rejected
    print(("pass " if rejected else "FAIL ") + "retrieval without a named layer rejected")

    groups = {"g1": {"a": 3, "b": 0, "c": 0}, "g2": {"a": 1, "b": 1, "c": 1}, "g3": {"a": 18, "b": 20, "c": 2},
              "g4": {"a": 30, "b": 1, "c": 0}, "g5": {"a": 4, "b": 0, "c": 1}}
    base = atrisk(groups)
    sup = atrisk(suppress(groups, 5))
    sizes = sizesonlyrisk(groups)
    print("synthetic groups, share of members whose label is inferable at 0.9 or more")
    print("  full counts", round(base, 4), "| small cells pooled", round(sup, 4), "| sizes only", sizes)
    expected = abs(base - 34 / 82) < 1e-9 and abs(sup - 31 / 82) < 1e-9 and sizes == 0.0
    problems += not expected
    print(("pass " if expected else "FAIL ") + "leakage arithmetic: homogeneous and skewed groups leak, pooling small cells does not fix skew")
    before = {"g2": {"a": 1, "b": 1, "c": 1}}
    after = {"g2": {"a": 1, "b": 1, "c": 2}}
    found = differencing(before, after)
    ok = found == [("g2", "c")]
    problems += not ok
    print(("pass " if ok else "FAIL ") + "differencing reveals a single joiner", found)
    texts = [("Hosts in tier 3 are trusted most", True), ("The highest ranked hosts get faster help", True),
             ("Protections can only be kept or strengthened", False), ("Everyone receives the same human fallback", False)]
    for text, leaky in texts:
        got = bool(phrasing(text))
        problems += got != leaky
        print(("pass " if got == leaky else "FAIL ") + "phrasing scan", repr(text), got)
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
