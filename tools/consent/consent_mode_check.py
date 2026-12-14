#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Composed-state check with the host-set consent-mode attribute.

This is a reconstruction, not the held checker: state = (consent, veto, session, control, mode).
Its counts are not comparable to the held 144 states and 1,202 transitions. Run the held checker
with a successor for that comparison.

Every state and every event is enumerated (not only reachable states). Event variants carry a
credential (actor, channel, fresh ticket), so non-host actors, forbidden channels, and stale tickets
are all tested. Channel and mode names come from policy/consent_mode_v1.aln.

Run:  python3 tools/consent/consent_mode_check.py [--shard PATH]
"""
import argparse
import itertools
import re
import sys
from collections import deque
from pathlib import Path

DEFAULT_SHARD = Path("policy/consent_mode_v1.aln")
BASE_EVENTS = ("grant", "lapse", "revoke", "to_nr", "to_r", "stop", "pause", "isolate", "recover",
               "veto_set", "veto_clear", "exit", "open", "fire")
ALWAYS_AVAILABLE = ("stop", "isolate", "recover", "veto_set", "exit")   # control events


def load(path):
    t = re.sub(r"(?m)#.*$", "", Path(path).read_text(encoding="utf-8"))
    m = re.search(r"consent_mode\s*=\s*\{(.*?)\};", t, re.S)
    if not m:
        raise ValueError("consent_mode block missing")
    body = m.group(1)
    s = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"\s*;', body))
    lists = {k: re.findall(r'"([^"]+)"', v) for k, v in re.findall(r"(\w+)\s*=\s*\[(.*?)\]\s*;", body, re.S)}
    for k in ("default", "toggle_channel", "revoke_enabled_in", "revoke_effect", "revoke_scope"):
        if k not in s:
            raise ValueError(f"missing {k}")
    if lists.get("values") != ["non_revocable", "revocable"]:
        raise ValueError("consent_mode values must be non_revocable, revocable")
    if s["default"] != "non_revocable" or s["revoke_effect"] != "consent_to_none" or s["revoke_scope"] != "consent_only":
        raise ValueError("model supports only the default non_revocable and revoke effect consent_to_none")
    return {"channel": s["toggle_channel"], "forbidden": lists.get("forbidden_channels", [])}


class Model:
    def __init__(self, cfg, with_attribute=True, mutant=None):
        self.cfg, self.attr, self.mutant = cfg, with_attribute, mutant
        self.channels = [cfg["channel"]] + cfg["forbidden"]
        self.creds = list(itertools.product(("host", "other"), self.channels, (True, False)))

    def states(self):
        modes = (0, 1) if self.attr else (0,)
        return itertools.product(range(3), range(2), range(2), range(4), modes)   # consent, veto, session, control, mode

    def events(self):
        base = BASE_EVENTS if self.attr else tuple(e for e in BASE_EVENTS if e not in ("revoke", "to_nr", "to_r"))
        return [(e, c) for e in base for c in self.creds]

    def step(self, s, ev):
        consent, veto, session, control, mode = s
        name, (actor, ch, fresh) = ev
        if actor != "host":
            return s, False
        ok_voice = fresh and (ch == self.cfg["channel"] or self.mutant == "toggle_any_channel")
        if name == "grant":
            return ((1, veto, session, control, mode), True) if fresh and consent == 0 else (s, False)
        if name == "lapse":
            return ((2, veto, session, control, mode), True) if fresh and consent == 1 else (s, False)
        if name == "revoke":
            if ok_voice and (mode == 1 or self.mutant == "revoke_in_nr") and consent in (1, 2):
                return (0, veto, session, 0 if self.mutant == "revoke_clears_control" else control, mode), True
            return s, False
        if name in ("to_nr", "to_r"):
            target = 0 if name == "to_nr" else 1
            if ok_voice and mode != target:
                return (consent, 0 if self.mutant == "toggle_clears_veto" else veto, session, control, target), True
            return s, False
        if name == "stop":
            return ((consent, veto, session, 2, mode), True) if control != 2 else (s, False)
        if name == "pause":
            return ((consent, veto, session, 1, mode), True) if control == 0 else (s, False)
        if name == "isolate":
            return ((consent, veto, session, 3, mode), True) if control != 3 else (s, False)
        if name == "recover":
            return ((consent, veto, session, 0, mode), True) if control != 0 else (s, False)
        if name == "veto_set":
            return ((consent, 1, session, control, mode), True) if veto == 0 else (s, False)
        if name == "veto_clear":
            return ((consent, 0, session, control, mode), True) if veto == 1 else (s, False)
        if name == "exit":
            return ((consent, veto, 0, control, mode), True) if session == 1 else (s, False)
        if name == "open":
            return ((consent, veto, 1, control, mode), True) if session == 0 else (s, False)
        if name == "fire":
            return (s, True) if consent == 1 and veto == 0 and session == 1 and control == 0 else (s, False)
        return s, False


def check(m):
    found, n, acc, changing = {}, 0, 0, 0
    states = list(m.states())
    events = m.events()
    for s in states:
        for ev in events:
            s2, ok = m.step(s, ev)
            n += 1
            acc += ok
            changing += s2 != s
            name, (actor, ch, fresh) = ev
            msgs = []
            if not ok and s2 != s:
                msgs.append("denied event changed state")
            if actor != "host" and ok:
                msgs.append("non-host event accepted")
            if name in ("to_nr", "to_r") and ok:
                if s2[:4] != s[:4]:
                    msgs.append("mode toggle changed something other than the mode")
                if ch != m.cfg["channel"] or not fresh:
                    msgs.append("mode toggled outside voice with a fresh ticket")
            if name == "revoke" and ok:
                if s[4] != 1:
                    msgs.append("revoke accepted outside the revocable mode")
                if s2[1:] != s[1:] or s2[0] != 0:
                    msgs.append("revoke changed something other than consent")
            if ok and name != "revoke" and s2[0] < s[0]:
                msgs.append("consent decreased outside revoke")
            if s[4] == 0 and ok and s2[0] < s[0]:
                msgs.append("consent decreased in the non-revocable mode")
            if name == "fire" and ok and not (s[0] == 1 and s[1] == 0 and s[2] == 1 and s[3] == 0):
                msgs.append("fire accepted without every gating condition")
            for msg in msgs:
                found.setdefault(msg, (s, ev))
        host = ("host", m.cfg["channel"], True)
        for name in ALWAYS_AVAILABLE:
            s2, ok = m.step(s, (name, host))
            noop = {"stop": s[3] == 2, "isolate": s[3] == 3, "recover": s[3] == 0, "veto_set": s[1] == 1, "exit": s[2] == 0}[name]
            if not ok and not noop:
                found.setdefault(f"control {name} not enabled in a state", (s, name))
    if m.attr:
        by = {}
        for s in states:
            by.setdefault(s[:4], []).append(s)
        for group in by.values():
            a, b = group[0], group[1]
            for ev in events:
                if ev[0] in ("revoke", "to_nr", "to_r"):
                    continue
                (sa, oa), (sb, ob) = m.step(a, ev), m.step(b, ev)
                if oa != ob or sa[:4] != sb[:4] or sa[4] != a[4] or sb[4] != b[4]:
                    found.setdefault("an event behaved differently depending on the mode", (a, ev))
    return {"states": len(states), "transitions": n, "accepted": acc, "state_changing": changing, "findings": found}


def reachable(m):
    start = (0, 0, 0, 0, 0)
    seen, q = {start}, deque([start])
    while q:
        s = q.popleft()
        for ev in m.events():
            s2, _ = m.step(s, ev)
            if s2 not in seen:
                seen.add(s2)
                q.append(s2)
    return len(seen)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", default=str(DEFAULT_SHARD))
    a = ap.parse_args(argv)
    try:
        cfg = load(a.shard)
    except (OSError, ValueError) as e:
        print("REFUSED:", e, file=sys.stderr)
        return 2
    rc = 0
    res = {}
    for label, attr in (("without the attribute", False), ("with the attribute", True)):
        m = Model(cfg, attr)
        r = check(m)
        res[attr] = r
        rc |= bool(r["findings"])
        print(f"{label}: states={r['states']} reachable={reachable(m)} transitions={r['transitions']} "
              f"accepted={r['accepted']} state_changing={r['state_changing']} violations={len(r['findings'])}")
        for msg, (s, ev) in r["findings"].items():
            print("   -", msg, s, ev)
    print(f"state growth: {res[True]['states'] / res[False]['states']:.2f}x; "
          f"transition growth: {res[True]['transitions'] / res[False]['transitions']:.2f}x")
    for label in ("toggle_any_channel", "revoke_in_nr", "toggle_clears_veto", "revoke_clears_control"):
        f = check(Model(cfg, True, label))["findings"]
        print(f"seeded defect [{label}] caught: {bool(f)}")
        rc |= not f
    return rc


if __name__ == "__main__":
    sys.exit(main())
