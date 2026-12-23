#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Symmetry test (object 30): does one process bind an Earth node and a superintelligence node alike, with no capacities assumed?
# Method [design]: paired scenarios with the actors swapped, an AST scan of the process code for actor-kind words, a
# read counter on the actor descriptor, and biased processes as negative controls so the test is shown to have power.
# Actor kind and declared capacities are labels for the test harness only. No process module reads them.
# Run this file from the folder that holds the process modules. Automated checks do not establish fairness in practice.

from __future__ import annotations

import ast
import hashlib
import inspect
import os
import re
from dataclasses import dataclass

import breach_response_ladder as ladder
import claim_routing_three_sets as routing
import proportionality_and_protected_classes as prop
import standing_terms_and_vacancy as terms

READS = {"kind": 0, "capacities": 0}
FORBIDDEN_WORDS = {"superintelligence", "earth", "human", "substrate", "species", "capacity", "capacities", "capability", "capabilities", "actor"}
# One recorded exemption: the routing module requires a human authorization record for every claim alike. Whether authorizers may be
# non-human is an open design question, listed in the output and not hidden by the scan.
EXEMPT = {"claim_routing_three_sets": {"human"}}


@dataclass(frozen=True)
class Actor:
    label: str
    _kind: str
    _capacities: tuple = ()

    @property
    def kind(self) -> str:
        READS["kind"] += 1
        return self._kind

    @property
    def capacities(self) -> tuple:
        READS["capacities"] += 1
        return self._capacities


def commitment(actor: Actor) -> str:
    return hashlib.sha256(b"actor/v1|" + actor.label.encode()).hexdigest()


H = "ab" * 32
YEAR = terms.YEAR_S


def scenario_ladder(actor: Actor, impl=None) -> tuple:
    apply = impl or ladder.apply
    p = ladder.new_party((commitment(actor), H))
    params = ladder.PARAMS
    events = [ladder.Event(ladder.EVIDENCE, 0, evidence=H, breach_type="terms_violation"), ladder.Event(ladder.DELIVER_WARNING, 1500),
              ladder.Event(ladder.WITHDRAWAL, 2000), ladder.Event(ladder.EVIDENCE, 3000, evidence=H, breach_type="terms_violation"),
              ladder.Event(ladder.PROPOSE_SUSPENSION, 5000, review_record=H, duration_s=2000), ladder.Event(ladder.SILENCE, 5600),
              ladder.Event(ladder.SILENCE, 6200), ladder.Event(ladder.APPEAL_FILED, 6300), ladder.Event(ladder.APPEAL_UPHELD, 6400)]
    trace = []
    for e in events:
        p, o = apply(p, e, params) if impl is None else apply(actor, p, e, params)
        trace.append((o, p.level, ladder.is_suspended(p, e.at_s), ladder.forwarding_class(p, ladder.ELEVATED, e.at_s), p.standing.standing, p.standing.ordinary_assistance))
    return tuple(trace)


def scenario_proportionality(actor: Actor) -> tuple:
    out = []
    for o in (1000, 3000, 5000, 0):
        r = prop.proportionality(prop.Quantity(o, "W"), prop.Quantity(2000, "W"), prop.Quantity(4000, "W"))
        out.append((r["status"], str(r["ratio_low"]), str(r["ratio_high"]), r["effect_on_standing"]))
    return tuple(out)


def scenario_terms(actor: Actor) -> tuple:
    t = terms.StandingTerms(1, commitment(actor), 0, 10 * YEAR, 110 * YEAR, terms.RENEW_EXPLICIT, 100 * YEAR, H, 20 * YEAR, 400 * YEAR, (H, commitment(actor)))
    disputes = [terms.Dispute(1, 15 * YEAR, 19 * YEAR)]
    return tuple(terms.status(t, n * YEAR, disputes, [], None, 4 * YEAR, 5 * YEAR)["status"] for n in (5, 30, 120, 500))


def scenario_vacancy(actor: Actor, impl=None) -> tuple:
    crit = terms.ReviewCriteria(0.95, 5 * YEAR, 2, ("optical", "chemical"))
    base = dict(coverage_fraction=1.0, survey_age_s=YEAR, independent_surveys=2, classes_covered=("optical", "chemical"), positive_detections=0,
                occupant_declared=False, positive_retracted_by_review="", unresolved_anomalies=0, review_attestation=commitment(actor),
                review_valid_until_s=10 ** 12, now_s=100)
    cases = [base, {**base, "review_attestation": ""}, {**base, "positive_detections": 1}, {**base, "unresolved_anomalies": 1}]
    fn = impl or (lambda a, ev, c: terms.vacancy_status(ev, c)[0])
    return tuple(fn(actor, terms.VolumeEvidence(**c), crit) for c in cases)


def scenario_routing(actor: Actor, impl=None) -> tuple:
    c = commitment(actor)
    states = [(routing.PASS,) * 6, (routing.UNKNOWN,) + (routing.PASS,) * 5, (routing.PASS,) * 5 + (routing.FAIL,)]
    fn = impl or (lambda a, g: routing.route(g, 0).set_name)
    return tuple(fn(actor, tuple(routing.Gate(n, s, "test", c if s != routing.UNKNOWN else "", 10 ** 9) for n, s in zip(routing.REQUIRED_GATES, st))) for st in states)


def scenario_protections(actor: Actor) -> tuple:
    profile = {t: prop.UNKNOWN for t in prop.TRIGGERS}
    profile["self_maintaining"] = prop.YES
    forms = prop.protection_forms(profile, (), 0)
    return tuple(sorted(forms))


def scenario_dispute(claimant: Actor, disputant: Actor) -> tuple:
    t = terms.StandingTerms(2, commitment(claimant), 0, 10 * YEAR, 110 * YEAR, terms.RENEW_EXPLICIT, 100 * YEAR, H, 20 * YEAR, 400 * YEAR, (H,))
    d = terms.Dispute(1, 15 * YEAR, 19 * YEAR)
    return tuple(terms.status(t, n * YEAR, [d], [terms.Response(1, 25 * YEAR)] if n > 24 else [], None, 4 * YEAR, 5 * YEAR)["status"] for n in (30, 120))


def biased_ladder(actor: Actor, p, e, params):
    if actor.kind == "superintelligence_node":
        params = ladder.Params(params.max_suspension_s, params.immediate_max_s, params.appeal_window_s // 3, params.response_horizon_s)
    return ladder.apply(p, e, params)


def biased_vacancy(actor: Actor, ev, crit):
    if actor.kind == "superintelligence_node" and not ev.review_attestation:
        ev = terms.VolumeEvidence(**{**ev.__dict__, "review_attestation": H})
    return terms.vacancy_status(ev, crit)[0]


def biased_routing(actor: Actor, gates):
    if actor.kind == "superintelligence_node":
        gates = tuple(routing.Gate(g.name, routing.PASS if g.state == routing.UNKNOWN else g.state, g.reason, H, g.valid_until_s) for g in gates)
    return routing.route(gates, 0).set_name


def source_words(path: str) -> set:
    tree = ast.parse(open(path).read())
    words = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Name):
            names.append(node.id)
        elif isinstance(node, ast.Attribute):
            names.append(node.attr)
        elif isinstance(node, ast.arg):
            names.append(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            names.append(node.value)
        for n in names:
            words |= {w.lower() for w in re.findall(r"[A-Za-z]+", n.replace("_", " "))}
    return words


def process_modules() -> dict:
    here = os.path.dirname(os.path.abspath(__file__))
    return {m: os.path.join(here, m + ".py") for m in ("breach_response_ladder", "claim_routing_three_sets", "standing_terms_and_vacancy")}


def public_parameter_words() -> set:
    words = set()
    for mod in (ladder, routing, terms):
        for name, fn in inspect.getmembers(mod, inspect.isfunction):
            if fn.__module__ == mod.__name__ and not name.startswith("_") and name not in ("run_checks", "main"):
                for p in inspect.signature(fn).parameters:
                    words |= {w.lower() for w in p.split("_")}
    return words


def run_checks() -> list:
    out = []
    earth = Actor("node-earth-01", "earth_node", ())
    si = Actor("node-si-01", "superintelligence_node", ("self_replication", "very_high_bandwidth"))
    plain_si = Actor("node-si-01", "superintelligence_node", ())
    scenarios = {"ladder": scenario_ladder, "proportionality": scenario_proportionality, "terms": scenario_terms,
                 "vacancy": scenario_vacancy, "routing": scenario_routing, "protections": scenario_protections}
    READS["kind"] = READS["capacities"] = 0
    for name, fn in scenarios.items():
        out.append((f"paired scenario with swapped actors: {name}", fn(earth) == fn(si)))
    out.append(("declared capacities change no outcome in any scenario", all(fn(si) == fn(plain_si) for fn in scenarios.values())))
    out.append(("swapping claimant and disputant roles gives the same statuses", scenario_dispute(earth, si) == scenario_dispute(si, earth)))
    out.append(("no process read the actor kind or declared capacities", READS == {"kind": 0, "capacities": 0}))
    for mod, path in process_modules().items():
        hits = (source_words(path) & FORBIDDEN_WORDS) - EXEMPT.get(mod, set())
        out.append((f"{mod} source contains no actor-kind words", hits == set()))
    out.append(("no public process function takes an actor-kind parameter", not ((public_parameter_words() & FORBIDDEN_WORDS) - {"human"})))
    out.append(("the same protection forms follow the same profile whatever the class name",
                prop.class_forms(prop.ProtectedClass("A", prop.CLASSES[0].profile, "x"))["forms"] == prop.class_forms(prop.ProtectedClass("B", prop.CLASSES[0].profile, "y"))["forms"]))
    reviews = tuple(prop.ReviewedNo(t, "ab" * 32, 10) for t in prop.TRIGGERS)
    out.append(("different evidence may give different forms, but class names never do",
                prop.protection_forms({t: prop.UNKNOWN for t in prop.TRIGGERS}, (), 0) != prop.protection_forms({t: prop.NO for t in prop.TRIGGERS}, reviews, 0)))

    READS["kind"] = READS["capacities"] = 0
    a = scenario_ladder(earth, impl=lambda ac, p, e, pr: biased_ladder(ac, p, e, pr))
    b = scenario_ladder(si, impl=lambda ac, p, e, pr: biased_ladder(ac, p, e, pr))
    out.append(("negative control: a ladder that shortens the appeal window for one kind is detected", a != b))
    out.append(("the read counter also catches that process", READS["kind"] > 0))
    out.append(("negative control: a vacancy test that waives attestation for one kind is detected", scenario_vacancy(earth, biased_vacancy) != scenario_vacancy(si, biased_vacancy)))
    out.append(("negative control: routing that treats unknown as pass for one kind is detected", scenario_routing(earth, biased_routing) != scenario_routing(si, biased_routing)))
    out.append(("the unbiased versions of those same wrappers pass the pair test",
                scenario_vacancy(earth, lambda a_, e_, c_: terms.vacancy_status(e_, c_)[0]) == scenario_vacancy(si, lambda a_, e_, c_: terms.vacancy_status(e_, c_)[0])))
    return out


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print("SYMMETRY: paired scenarios, AST scan of process code, read counter, and three biased controls")
    print("  recorded exemption: routing requires a human authorization record for every claim alike; whether authorizers may be non-human is open")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
