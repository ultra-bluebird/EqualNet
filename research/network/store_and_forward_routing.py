#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Store-and-forward routing from a precommitted contact plan. A node decides locally from the committed plan,
# its own clock, and declared refusals. No node needs Earth's permission.
# Labels: [established] standard method, [derived] derived here, [assumption], [design] proposal.
# Times are integer seconds, rates are bits per second, power is milliwatts, energy is millijoules.
# The route search is earliest-arrival over a time-varying contact graph, in the style of contact graph
# routing [design: the published CGR specification was not consulted here].

from __future__ import annotations

import hashlib
import heapq
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Contact:
    contact_id: int
    from_node: str
    to_node: str
    start_s: int
    end_s: int
    rate_bps: int
    one_way_delay_s: int
    tx_power_mw: int
    energy_budget_mj: int

    def validate(self) -> None:
        for name in ("contact_id", "start_s", "end_s", "rate_bps", "one_way_delay_s", "tx_power_mw", "energy_budget_mj"):
            v = getattr(self, name)
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.rate_bps == 0 or self.end_s <= self.start_s or self.from_node == self.to_node:
            raise ValueError("contact needs a positive rate, a positive window, and two different nodes")


@dataclass(frozen=True)
class ContactPlan:
    version: int
    effective_from_s: int
    effective_until_s: int
    contacts: tuple

    def canonical(self) -> bytes:
        body = {"version": self.version, "effective_from_s": self.effective_from_s,
                "effective_until_s": self.effective_until_s,
                "contacts": [[c.contact_id, c.from_node, c.to_node, c.start_s, c.end_s, c.rate_bps,
                              c.one_way_delay_s, c.tx_power_mw, c.energy_budget_mj] for c in self.contacts]}
        return json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    def commitment(self) -> str:
        return hashlib.sha256(self.canonical()).hexdigest()


class PlanLedger:
    """Append-only. A new plan takes effect only from its own effective time and never rewrites an earlier one."""

    def __init__(self) -> None:
        self._plans: list = []
        self._commitments: list = []

    def append(self, plan: ContactPlan) -> str:
        ids = [c.contact_id for c in plan.contacts]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate contact ids")
        for c in plan.contacts:
            c.validate()
        if plan.effective_until_s <= plan.effective_from_s:
            raise ValueError("plan window must be positive")
        if self._plans:
            last = self._plans[-1]
            if plan.version != last.version + 1:
                raise ValueError("plan versions must increase by one")
            if plan.effective_from_s < last.effective_from_s:
                raise ValueError("a new plan cannot take effect before the previous plan began")
        elif plan.version < 1:
            raise ValueError("first plan version must be at least 1")
        self._plans.append(plan)
        self._commitments.append(plan.commitment())
        return self._commitments[-1]

    def plan_at(self, now_s: int):
        for plan, committed in reversed(list(zip(self._plans, self._commitments))):
            if plan.effective_from_s <= now_s < plan.effective_until_s:
                if plan.commitment() != committed:
                    return None, "PLAN_TAMPERED"
                return plan, "OK"
        return None, "PLAN_NOT_EFFECTIVE"


@dataclass(frozen=True)
class Hop:
    contact_id: int
    from_node: str
    to_node: str
    tx_start_s: int
    tx_end_s: int
    arrival_s: int
    energy_mj: int


@dataclass(frozen=True)
class RouteResult:
    status: str
    hops: tuple
    arrival_s: int | None
    detail: str


def _duration_s(size_bits: int, rate_bps: int) -> int:
    return max(1, -(-size_bits // rate_bps))


def find_route(plan: ContactPlan, source: str, destination: str, ready_s: int, size_bits: int, expires_s: int,
               guard_s: int, refusing_nodes: frozenset, used_bits: dict, used_energy_mj: dict,
               relay_storage_bits: dict) -> RouteResult:
    if size_bits <= 0 or guard_s < 0 or ready_s < 0:
        return RouteResult("BAD_INPUT", (), None, "size, guard, and ready time must be valid")
    if source == destination:
        return RouteResult("OK", (), ready_s, "source is the destination")
    if destination in refusing_nodes:
        return RouteResult("DESTINATION_DECLINED", (), None, "the destination has declined this scope")
    best = {source: ready_s}
    via = {}
    heap = [(ready_s, 0, source)]
    order = 0
    while heap:
        t_u, _, u = heapq.heappop(heap)
        if t_u > best.get(u, t_u):
            continue
        if u == destination:
            break
        if u != source and u in refusing_nodes:
            continue
        for c in sorted((c for c in plan.contacts if c.from_node == u), key=lambda c: c.contact_id):
            if c.to_node != destination and c.to_node in refusing_nodes:
                continue
            lo, hi = c.start_s + guard_s, c.end_s - guard_s
            if hi <= lo:
                continue
            start = max(t_u, lo)
            dur = _duration_s(size_bits, c.rate_bps)
            end = start + dur
            if end > hi:
                continue
            if used_bits.get(c.contact_id, 0) + size_bits > c.rate_bps * (hi - lo):
                continue
            energy = c.tx_power_mw * dur
            if used_energy_mj.get(c.contact_id, 0) + energy > c.energy_budget_mj:
                continue
            arrive = end + c.one_way_delay_s
            if arrive > expires_s:
                continue
            if arrive < best.get(c.to_node, arrive + 1):
                best[c.to_node] = arrive
                via[c.to_node] = Hop(c.contact_id, u, c.to_node, start, end, arrive, energy)
                order += 1
                heapq.heappush(heap, (arrive, order, c.to_node))
    if destination not in via:
        status = "EXPIRED" if ready_s > expires_s else "NO_ROUTE"
        return RouteResult(status, (), None, "no feasible chain of contacts")
    hops = []
    node = destination
    while node != source:
        hops.append(via[node])
        node = via[node].from_node
    hops.reverse()
    arrival_at = ready_s
    for h in hops:
        waited = h.tx_start_s - arrival_at
        if h.from_node != source and waited > 0 and relay_storage_bits.get(h.from_node, 0) < size_bits:
            return RouteResult("STORAGE_INSUFFICIENT", tuple(hops), None,
                               f"{h.from_node} must hold the bundle for {waited} s without enough storage")
        arrival_at = h.arrival_s
    return RouteResult("OK", tuple(hops), hops[-1].arrival_s, f"{len(hops)} hops")


def commit_route(result: RouteResult, size_bits: int, used_bits: dict, used_energy_mj: dict) -> None:
    if result.status != "OK":
        raise ValueError("only an OK route can be committed")
    for h in result.hops:
        used_bits[h.contact_id] = used_bits.get(h.contact_id, 0) + size_bits
        used_energy_mj[h.contact_id] = used_energy_mj.get(h.contact_id, 0) + h.energy_mj


def decide_locally(ledger: PlanLedger, node: str, destination: str, now_s: int, size_bits: int, expires_s: int,
                   guard_s: int, refusing_nodes: frozenset, relay_storage_bits: dict):
    # Uses only the committed plan, the node's own clock reading, and declared refusals.
    plan, status = ledger.plan_at(now_s)
    if plan is None:
        return RouteResult(status, (), None, "no usable plan"), None
    route = find_route(plan, node, destination, now_s, size_bits, expires_s, guard_s, refusing_nodes, {}, {}, relay_storage_bits)
    return route, (route.hops[0] if route.status == "OK" and route.hops else None)


def run_checks() -> list:
    out = []
    C = Contact
    chain = ContactPlan(1, 0, 10**9, (
        C(1, "E", "A", 100, 400, 1000, 10, 2000, 10**9),
        C(2, "A", "B", 500, 900, 1000, 20, 2000, 10**9)))
    none = frozenset()
    r = find_route(chain, "E", "B", 0, 5000, 10**8, 0, none, {}, {}, {"A": 10**9})
    out.append(("chain route arrival is hand-computed", r.status == "OK" and r.arrival_s == 500 + 5 + 20 and r.hops[0].tx_start_s == 100))
    out.append(("the relay waits for the next contact", r.hops[1].tx_start_s == 500))
    r2 = find_route(chain, "E", "B", 0, 5000, 10**8, 0, none, {}, {}, {})
    out.append(("a relay without storage is refused when it must wait", r2.status == "STORAGE_INSUFFICIENT"))
    out.append(("expiry is respected", find_route(chain, "E", "B", 0, 5000, 400, 0, none, {}, {}, {"A": 10**9}).status in ("NO_ROUTE", "EXPIRED")))
    out.append(("a bundle too large for the window finds no route", find_route(chain, "E", "B", 0, 400_000, 10**8, 0, none, {}, {}, {"A": 10**9}).status == "NO_ROUTE"))
    out.append(("guard time can remove a narrow window",
                find_route(ContactPlan(1, 0, 10**9, (C(1, "E", "B", 100, 110, 1000, 1, 1, 10**9),)), "E", "B", 0, 1000, 10**6, 6, none, {}, {}, {}).status == "NO_ROUTE"))
    out.append(("a narrow window works with no guard",
                find_route(ContactPlan(1, 0, 10**9, (C(1, "E", "B", 100, 110, 1000, 1, 1, 10**9),)), "E", "B", 0, 1000, 10**6, 0, none, {}, {}, {}).status == "OK"))

    alt = ContactPlan(1, 0, 10**9, (
        C(1, "E", "A", 0, 1000, 1000, 10, 100, 10**9), C(2, "A", "D", 0, 1000, 1000, 10, 100, 10**9),
        C(3, "E", "B", 0, 1000, 1000, 400, 100, 10**9), C(4, "B", "D", 0, 1000, 1000, 400, 100, 10**9),
        C(5, "E", "D", 0, 1000, 1000, 5000, 100, 10**9)))
    ra = find_route(alt, "E", "D", 0, 1000, 10**9, 0, none, {}, {}, {"A": 1, "B": 1})
    out.append(("earlier arrival beats fewer hops", ra.status == "OK" and [h.contact_id for h in ra.hops] == [1, 2]))
    out.append(("a declining relay is routed around, never forced",
                [h.contact_id for h in find_route(alt, "E", "D", 0, 1000, 10**9, 0, frozenset({"A"}), {}, {}, {"A": 1, "B": 1}).hops] == [3, 4]))
    out.append(("a declining destination is refused",
                find_route(alt, "E", "D", 0, 1000, 10**9, 0, frozenset({"D"}), {}, {}, {}).status == "DESTINATION_DECLINED"))
    out.append(("energy budget removes a contact",
                find_route(ContactPlan(1, 0, 10**9, (C(1, "E", "B", 0, 1000, 1000, 1, 1000, 500),)), "E", "B", 0, 1000, 10**6, 0, none, {}, {}, {}).status == "NO_ROUTE"))

    used_bits, used_e = {}, {}
    one = ContactPlan(1, 0, 10**9, (C(1, "E", "B", 0, 10, 1000, 1, 1, 10**9),))
    first = find_route(one, "E", "B", 0, 6000, 10**6, 0, none, used_bits, used_e, {})
    commit_route(first, 6000, used_bits, used_e)
    second = find_route(one, "E", "B", 0, 6000, 10**6, 0, none, used_bits, used_e, {})
    out.append(("a second bundle is refused once capacity is used", first.status == "OK" and second.status == "NO_ROUTE"))

    years = 133_000_000
    far = ContactPlan(1, 0, 10**10, (C(1, "E", "P", 0, 10**6, 100, years, 10**6, 10**15),))
    rf = find_route(far, "E", "P", 0, 1000, 10**10, 0, none, {}, {}, {})
    out.append(("a multi-year delay is routed exactly", rf.status == "OK" and rf.arrival_s == 10 + years))

    nodes_without_earth = ContactPlan(1, 0, 10**9, (C(1, "X", "Y", 0, 100, 100, 3, 1, 10**9), C(2, "Y", "Z", 50, 200, 100, 3, 1, 10**9)))
    rz = find_route(nodes_without_earth, "X", "Z", 0, 100, 10**6, 0, none, {}, {}, {"Y": 10**9})
    out.append(("routing between other nodes needs no Earth contact", rz.status == "OK"))
    with_earth = ContactPlan(1, 0, 10**9, nodes_without_earth.contacts + (C(3, "E", "X", 0, 100, 100, 10**8, 1, 10**9),))
    rz2 = find_route(with_earth, "X", "Z", 0, 100, 10**6, 0, none, {}, {}, {"Y": 10**9})
    out.append(("adding or removing Earth contacts leaves their route unchanged", rz2.hops == rz.hops))
    d1 = find_route(alt, "E", "D", 0, 1000, 10**9, 0, none, {}, {}, {"A": 1, "B": 1})
    d2 = find_route(alt, "E", "D", 0, 1000, 10**9, 0, none, {}, {}, {"A": 1, "B": 1})
    out.append(("the same inputs give the same route", d1 == d2))

    led = PlanLedger()
    p1 = ContactPlan(1, 0, 1000, (C(1, "E", "A", 0, 1000, 100, 1, 1, 10**9),))
    led.append(p1)
    p2 = ContactPlan(2, 500, 2000, (C(1, "E", "B", 0, 2000, 100, 1, 1, 10**9),))
    led.append(p2)
    out.append(("the latest effective plan is used", led.plan_at(600)[0].version == 2 and led.plan_at(100)[0].version == 1))
    out.append(("an unannounced time has no plan", led.plan_at(5000)[1] == "PLAN_NOT_EFFECTIVE"))
    out.append(("a skipped version is refused", _raises(lambda: led.append(ContactPlan(5, 600, 3000, ())))))
    out.append(("a plan cannot start before the previous one", _raises(lambda: led.append(ContactPlan(3, 100, 3000, ())))))
    out.append(("duplicate contact ids are refused", _raises(lambda: PlanLedger().append(ContactPlan(1, 0, 10, (C(1, "A", "B", 0, 5, 1, 1, 1, 1), C(1, "B", "C", 0, 5, 1, 1, 1, 1)))))))
    tampered = PlanLedger()
    tampered.append(p1)
    object.__setattr__(tampered._plans[0], "contacts", (C(1, "E", "Z", 0, 1000, 100, 1, 1, 10**9),))
    out.append(("a changed plan is detected", tampered.plan_at(10)[1] == "PLAN_TAMPERED"))
    route, first_hop = decide_locally(led, "E", "B", 600, 100, 10**6, 0, none, {})
    out.append(("local decision names the first contact", route.status == "OK" and first_hop.contact_id == 1 and first_hop.to_node == "B"))
    out.append(("a decision with no plan is refused", decide_locally(led, "E", "B", 9999, 100, 10**6, 0, none, {})[0].status == "PLAN_NOT_EFFECTIVE"))
    return out


def _raises(fn) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    C = Contact
    plan = ContactPlan(1, 0, 10**11, (C(1, "Earth", "RelayA", 0, 10**6, 100, 3600, 10**6, 10**14),
                                      C(2, "RelayA", "NodeP", 10**6, 2 * 10**6, 100, 133_000_000, 10**6, 10**14)))
    r = find_route(plan, "Earth", "NodeP", 0, 8000, 10**10, 30, frozenset(), {}, {}, {"RelayA": 10**6})
    print("EXAMPLE (illustrative plan, not data)")
    print("  status:", r.status, "| arrival (years):", None if r.arrival_s is None else round(r.arrival_s / 31557600, 3))
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
