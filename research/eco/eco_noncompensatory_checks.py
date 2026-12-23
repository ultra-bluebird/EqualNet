# SPDX-License-Identifier: MIT OR Apache-2.0
"""Non-compensatory, tighten-only classification for eco corridors.

Classes are ordered ALLOW < UNRESOLVED < DENY and composed by taking the most severe (a join): a good value for one
parameter never offsets a bad one, and empty evidence is UNRESOLVED, never ALLOW. A corridor has an optional floor
(a minimum) and an optional ceiling (a maximum); a limit counts only when it is verified and declared. Updates may raise
floors and lower ceilings, never the reverse. The output is a classification only; nothing is actuated.
Tier A (assumed). Standard library only.
"""
import math, random, unittest

ALLOW, UNRESOLVED, DENY = "ALLOW", "UNRESOLVED", "DENY"
RANK = {ALLOW: 0, UNRESOLVED: 1, DENY: 2}


class LoosenError(ValueError):
    pass


def join2(a, b):
    return a if RANK[a] >= RANK[b] else b


def join_all(classes):
    classes = list(classes)
    if not classes:
        return UNRESOLVED
    out = classes[0]
    for c in classes[1:]:
        out = join2(out, c)
    return out


def make_corridor(parameter, unit, floor=None, ceiling=None, verified=False):
    if floor is not None and ceiling is not None and floor > ceiling:
        raise ValueError("floor must not exceed ceiling")
    return {"parameter": parameter, "unit": unit, "floor": floor, "ceiling": ceiling, "verified": bool(verified)}


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def classify_value(obs, corridor):
    if not corridor.get("verified"):
        return UNRESOLVED
    fl, ce = corridor.get("floor"), corridor.get("ceiling")
    if fl is None and ce is None:
        return UNRESOLVED
    if obs.get("unit") != corridor.get("unit"):
        return UNRESOLVED
    v = obs.get("value")
    if isinstance(v, (tuple, list)):
        if len(v) != 2:
            return UNRESOLVED
        lo, hi = v
    else:
        lo = hi = v
    if not (_is_num(lo) and _is_num(hi)) or lo > hi:
        return UNRESOLVED
    if (fl is not None and hi < fl) or (ce is not None and lo > ce):
        return DENY
    if (fl is None or lo >= fl) and (ce is None or hi <= ce):
        return ALLOW
    return UNRESOLVED


def classify_parameter(observations, components):
    if not observations or not components:
        return UNRESOLVED
    return join_all(join_all(classify_value(o, c) for c in components) for o in observations)


def classify_system(evidence, corridors, required):
    required = list(required)
    if not required:
        return UNRESOLVED, {}
    per = {p: classify_parameter(evidence.get(p, []), corridors.get(p, [])) for p in required}
    return join_all(per.values()), per


def tighten_pair(c1, c2):
    for c in (c1, c2):
        if not c.get("verified") or (c.get("floor") is None and c.get("ceiling") is None):
            raise ValueError("only verified, declared corridors can be merged")
    if c1["parameter"] != c2["parameter"] or c1["unit"] != c2["unit"]:
        raise ValueError("corridors must share parameter and unit")
    floors = [c["floor"] for c in (c1, c2) if c["floor"] is not None]
    ceilings = [c["ceiling"] for c in (c1, c2) if c["ceiling"] is not None]
    return {"parameter": c1["parameter"], "unit": c1["unit"], "floor": max(floors) if floors else None,
            "ceiling": min(ceilings) if ceilings else None, "verified": True}


def update_corridor(old, new):
    if old["parameter"] != new["parameter"] or old["unit"] != new["unit"]:
        raise LoosenError("parameter and unit cannot change")
    if old.get("verified") and not new.get("verified"):
        raise LoosenError("a verified limit cannot become unverified")
    for key, stricter in (("floor", max), ("ceiling", min)):
        o, n = old.get(key), new.get(key)
        if o is not None and (n is None or stricter(o, n) != n):
            raise LoosenError(key + " may only move in the tightening direction")
    return dict(new)


GRID = [x / 2 for x in range(0, 21)]


def rand_corridor(rng, verified=True, declared=True):
    while True:
        fl, ce = rng.choice([None] + GRID), rng.choice([None] + GRID)
        if fl is not None and ce is not None and fl > ce:
            fl, ce = ce, fl
        if declared and fl is None and ce is None:
            continue
        return {"parameter": "p", "unit": "u", "floor": fl, "ceiling": ce, "verified": verified}


def rand_obs(rng):
    r = rng.random()
    if r < 0.05:
        return {"value": None, "unit": "u"}
    if r < 0.10:
        return {"value": rng.choice(GRID), "unit": "other"}
    x = rng.choice(GRID)
    if r < 0.5:
        return {"value": x, "unit": "u"}
    return {"value": (x, x + rng.choice([0, 0.5, 1, 2, 3])), "unit": "u"}


class Tests(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(2026)

    def test_join_is_a_semilattice_with_deny_on_top(self):
        cs = [ALLOW, UNRESOLVED, DENY]
        for _ in range(2000):
            a, b, c = (self.rng.choice(cs) for _ in range(3))
            self.assertEqual(join2(a, b), join2(b, a))
            self.assertEqual(join2(join2(a, b), c), join2(a, join2(b, c)))
            self.assertEqual(join2(a, a), a)
            self.assertEqual(join2(a, DENY), DENY)
        self.assertEqual(join2(ALLOW, UNRESOLVED), UNRESOLVED)

    def test_a_breach_cannot_be_offset_by_any_number_of_good_values(self):
        c = [make_corridor("p", "u", 2.0, 8.0, True)]
        for _ in range(500):
            good = [{"value": self.rng.choice([2.0, 5.0, 8.0]), "unit": "u"} for _ in range(self.rng.randint(1, 30))]
            bad = {"value": self.rng.choice([1.5, 8.5, 100.0]), "unit": "u"}
            obs = good + [bad]
            self.rng.shuffle(obs)
            self.assertEqual(classify_parameter(obs, c), DENY)

    def test_empty_evidence_is_never_allow(self):
        c = {"p": [make_corridor("p", "u", 0.0, 10.0, True)]}
        self.assertEqual(classify_parameter([], c["p"]), UNRESOLVED)
        self.assertEqual(classify_parameter([{"value": 5.0, "unit": "u"}], []), UNRESOLVED)
        self.assertEqual(classify_system({}, c, ["p"])[0], UNRESOLVED)
        self.assertEqual(classify_system({"p": [{"value": 5.0, "unit": "u"}]}, c, [])[0], UNRESOLVED)
        self.assertEqual(classify_system({"p": [{"value": 5.0, "unit": "u"}]}, {}, ["p"])[0], UNRESOLVED)
        self.assertEqual(classify_system({"p": [{"value": None, "unit": "u"}]}, c, ["p"])[0], UNRESOLVED)
        self.assertEqual(join_all([]), UNRESOLVED)

    def test_adding_evidence_never_lowers_a_non_empty_result_and_deny_is_absorbing(self):
        for _ in range(3000):
            comps = [rand_corridor(self.rng) for _ in range(self.rng.randint(1, 3))]
            obs = [rand_obs(self.rng) for _ in range(self.rng.randint(1, 4))]
            before = classify_parameter(obs, comps)
            after = classify_parameter(obs + [rand_obs(self.rng)], comps)
            self.assertGreaterEqual(RANK[after], RANK[before])
            if before == DENY:
                self.assertEqual(after, DENY)

    def test_adding_components_or_required_parameters_never_loosens(self):
        for _ in range(3000):
            comps = [rand_corridor(self.rng) for _ in range(self.rng.randint(1, 3))]
            obs = [rand_obs(self.rng) for _ in range(self.rng.randint(1, 4))]
            before = classify_parameter(obs, comps)
            after = classify_parameter(obs, comps + [rand_corridor(self.rng, verified=self.rng.random() < 0.8)])
            self.assertGreaterEqual(RANK[after], RANK[before])
        ev = {"a": [{"value": 5.0, "unit": "u"}], "b": [{"value": 5.0, "unit": "u"}]}
        cor = {"a": [make_corridor("a", "u", 0.0, 10.0, True)], "b": [make_corridor("b", "u", 0.0, 10.0, True)]}
        one, _ = classify_system(ev, cor, ["a"])
        two, _ = classify_system(ev, cor, ["a", "b"])
        three, _ = classify_system(ev, cor, ["a", "b", "missing"])
        self.assertEqual((one, two, three), (ALLOW, ALLOW, UNRESOLVED))

    def test_merged_corridor_equals_the_join_of_its_parts(self):
        for _ in range(4000):
            c1, c2 = rand_corridor(self.rng), rand_corridor(self.rng)
            m = tighten_pair(c1, c2)
            o = rand_obs(self.rng)
            self.assertEqual(classify_value(o, m), join2(classify_value(o, c1), classify_value(o, c2)), (c1, c2, o))
            if m["floor"] is not None:
                self.assertTrue(all(m["floor"] >= c["floor"] for c in (c1, c2) if c["floor"] is not None))
            if m["ceiling"] is not None:
                self.assertTrue(all(m["ceiling"] <= c["ceiling"] for c in (c1, c2) if c["ceiling"] is not None))

    def test_updates_accept_only_tightening_and_tightening_never_lowers_a_result(self):
        accepted = rejected = 0
        for _ in range(4000):
            old, new = rand_corridor(self.rng), rand_corridor(self.rng, verified=self.rng.random() < 0.9)
            try:
                upd = update_corridor(old, new)
            except LoosenError:
                rejected += 1
                if old["floor"] is not None and new["floor"] is not None and new["floor"] >= old["floor"] and \
                        (old["ceiling"] is None or (new["ceiling"] is not None and new["ceiling"] <= old["ceiling"])) and new["verified"]:
                    self.fail("a tightening update was refused")
                continue
            accepted += 1
            o = rand_obs(self.rng)
            self.assertGreaterEqual(RANK[classify_value(o, upd)], RANK[classify_value(o, old)])
        self.assertGreater(accepted, 100)
        self.assertGreater(rejected, 100)
        with self.assertRaises(LoosenError):
            update_corridor(make_corridor("p", "u", 5.0, 9.0, True), make_corridor("p", "u", 4.0, 9.0, True))
        with self.assertRaises(LoosenError):
            update_corridor(make_corridor("p", "u", 5.0, 9.0, True), make_corridor("p", "u", 5.0, 9.5, True))
        with self.assertRaises(LoosenError):
            update_corridor(make_corridor("p", "u", 5.0, None, True), make_corridor("p", "u", None, 9.0, True))

    def test_unit_mismatch_unverified_and_undeclared_limits_never_allow(self):
        o = {"value": 5.0, "unit": "u"}
        self.assertEqual(classify_value(dict(o, unit="v"), make_corridor("p", "u", 0.0, 10.0, True)), UNRESOLVED)
        self.assertEqual(classify_value(o, make_corridor("p", "u", 0.0, 10.0, False)), UNRESOLVED)
        self.assertEqual(classify_value(o, make_corridor("p", "u", None, None, True)), UNRESOLVED)
        self.assertEqual(classify_value({"value": 50.0, "unit": "u"}, make_corridor("p", "u", 0.0, 10.0, False)), UNRESOLVED)

    def test_allow_only_when_everything_required_allows(self):
        for _ in range(3000):
            req = ["a", "b"]
            cor = {p: [rand_corridor(self.rng) for _ in range(self.rng.randint(0, 2))] for p in req}
            ev = {p: [rand_obs(self.rng) for _ in range(self.rng.randint(0, 3))] for p in req}
            res, per = classify_system(ev, cor, req)
            if res == ALLOW:
                for p in req:
                    self.assertTrue(ev[p] and cor[p])
                    self.assertTrue(all(classify_value(o, c) == ALLOW for o in ev[p] for c in cor[p]))


if __name__ == "__main__":
    unittest.main()
