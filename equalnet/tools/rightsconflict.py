import sys
from pathlib import Path

import yaml

ORIGINS = ("needderived", "convention", "mixed", "undetermined")
TOL = 1e-9


def checkrange(rng, label, positive):
    if not isinstance(rng, dict) or set(rng) != {"low", "high"}:
        raise ValueError(label + " needs low and high")
    for v in rng.values():
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(label + " must be numeric")
    if rng["low"] > rng["high"]:
        raise ValueError(label + " low exceeds high")
    if positive and rng["low"] <= 0:
        raise ValueError(label + " must be positive")
    if not positive and rng["low"] < 0:
        raise ValueError(label + " must not be negative")


def resolve(case):
    beings = {b["being"]: b for b in case["beings"]}
    if len(beings) != len(case["beings"]) or len(beings) < 2:
        raise ValueError("beings must be unique and at least two")
    if len({b["unit"] for b in beings.values()}) != 1:
        raise ValueError("beings must share one unit")
    for name, b in beings.items():
        checkrange(b["need"], name + " need", True)
        if not (0 < b["floor"] <= 1.0):
            raise ValueError(name + " floor must be in (0, 1]")
    names = [o["option"] for o in case["options"]]
    if not names or len(set(names)) != len(names):
        raise ValueError("options must be unique and non-empty")
    rows = {}
    for opt in case["options"]:
        if set(opt["burdens"]) != set(beings):
            raise ValueError(opt["option"] + " must give a burden for every being")
        ratios = {}
        for name, b in beings.items():
            checkrange(opt["burdens"][name], opt["option"] + " " + name + " burden", False)
            burden, need = opt["burdens"][name], b["need"]
            ratios[name] = (burden["low"] / need["high"], burden["high"] / need["low"])
        floorstate = {}
        for name, (lo, hi) in ratios.items():
            floor = beings[name]["floor"]
            floorstate[name] = "certainbreach" if lo >= floor else ("possiblebreach" if hi >= floor else "clear")
        highs = [hi for _, hi in ratios.values()]
        lows = [lo for lo, _ in ratios.values()]
        rows[opt["option"]] = {"ratios": ratios, "floors": floorstate,
                               "worst": max(highs), "dmax": max(highs) - min(lows)}
    return rows


def decide(case):
    rows = resolve(case)
    feasible = [n for n, r in rows.items() if all(s == "clear" for s in r["floors"].values())]
    if not feasible:
        candidates = [n for n, r in rows.items() if "certainbreach" not in r["floors"].values()]
        return {"status": "nofeasibleoption", "chosen": candidates, "rows": rows}
    keyed = {n: (round(rows[n]["worst"], 9), round(rows[n]["dmax"], 9)) for n in feasible}
    best = min(keyed.values())
    chosen = [n for n in feasible if keyed[n] == best]
    return {"status": "selected" if len(chosen) == 1 else "tie", "chosen": chosen, "rows": rows}


def checktaxonomy(tax):
    problems = []
    cats = set(tax["needcategories"])
    seen = set()
    for p in tax["protections"]:
        if p["id"] in seen:
            problems.append("duplicate " + p["id"])
        seen.add(p["id"])
        if p["origin"] not in ORIGINS:
            problems.append(p["id"] + " bad origin")
        if not set(p["needs"]) <= cats:
            problems.append(p["id"] + " unknown need category")
        if p["origin"] == "needderived" and not p["needs"]:
            problems.append(p["id"] + " needderived without a need")
        if p["origin"] == "convention" and p["needs"]:
            problems.append(p["id"] + " convention should not claim a need")
        if not p["evidenceneeded"]:
            problems.append(p["id"] + " lacks evidenceneeded")
    return problems


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    tax = yaml.safe_load((root / "vocabulary" / "rightstaxonomy.yaml").read_text(encoding="utf-8"))
    data = yaml.safe_load((root / "examples" / "conflictcases.yaml").read_text(encoding="utf-8"))
    problems = 0
    errs = checktaxonomy(tax)
    problems += len(errs)
    print("taxonomy protections", len(tax["protections"]), "problems", errs)
    for case in data["cases"]:
        res = decide(case)
        ok = res["status"] == case["expect"]["status"] and sorted(res["chosen"]) == sorted(case["expect"]["chosen"])
        problems += not ok
        print(("pass " if ok else "FAIL ") + case["name"], res["status"], res["chosen"])
        if case["name"] == "beesandcrops":
            for n, r in res["rows"].items():
                print("  ", n, "worst", round(r["worst"], 3), "dmax", round(r["dmax"], 3), r["floors"])
    broken = {"beings": [{"being": "a", "need": {"low": 10, "high": 10}, "floor": 0.5, "unit": "u"},
                         {"being": "b", "need": {"low": 10, "high": 10}, "floor": 0.5, "unit": "u"}],
              "options": [{"option": "x", "burdens": {"a": {"low": 0, "high": 1}}}]}
    try:
        decide(broken)
        rejected = False
    except ValueError:
        rejected = True
    problems += not rejected
    print(("pass " if rejected else "FAIL ") + "option missing a being rejected")
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
