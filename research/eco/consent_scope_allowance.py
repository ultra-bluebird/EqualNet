# SPDX-License-Identifier: MIT OR Apache-2.0
"""Scoped, expiring data-sharing allowances for eco data. Allowances never touch consent state.

An allowance covers one operation: one purpose, recipient and interface, named datasets and fields, shareable data
classes only, a record cap, a use cap (default one use), a hard expiry and a retention limit. Issuing needs a
qualification result that is ALLOW (eligible for human submission review) and a policy that declares every cap; a missing
cap refuses issuance. Authorization is a pure check that reads a frozen copy of the consent view; the effective
permission is the allowance intersected with consent. Results use ALLOW, UNRESOLVED, DENY with DENY highest. Nothing is
sent. Host-local data is never shareable. Tier A (assumed). Standard library only.
"""
import copy, datetime, random, types, unittest
import eco_noncompensatory_checks as K
import submission_qualification as Q

NEVER_SHAREABLE = ("host-local",)
REQUIRED_POLICY = ("purposes", "recipients", "interfaces", "max_ttl_seconds", "max_records_cap", "max_retention_seconds", "shareable_classes")


class LoosenError(ValueError):
    pass


def _aware(s):
    try:
        d = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo is not None and d.utcoffset() is not None else None


def _freeze(x):
    if isinstance(x, dict):
        return types.MappingProxyType({k: _freeze(v) for k, v in x.items()})
    if isinstance(x, (list, tuple, set, frozenset)):
        return tuple(_freeze(v) for v in x)
    return x


class AllowanceStore:
    def __init__(self, policy):
        missing = [k for k in REQUIRED_POLICY if not policy.get(k)]
        if missing:
            raise ValueError("policy must declare: " + ", ".join(missing))
        self.policy = copy.deepcopy(policy)
        self._issued, self._uses, self._revoked = {}, [], set()

    def issue(self, req, qualification, issued_at):
        if not isinstance(qualification, dict) or qualification.get("classification") != K.ALLOW or qualification.get("sends") is not False:
            raise PermissionError("the material is not eligible for human submission review")
        t0 = _aware(issued_at)
        if t0 is None:
            raise ValueError("issued_at must be timezone-aware")
        for f in ("allowance_id", "operation_id", "purpose", "recipient_id", "interface", "datasets", "fields", "data_classes", "max_records", "expires_at", "retention_seconds"):
            if req.get(f) in (None, "", [], ()):
                raise ValueError("missing " + f)
        aid, p = req["allowance_id"], self.policy
        if aid in self._issued:
            raise ValueError("allowance_id already used: renewal needs a new operation and a new id")
        if req["purpose"] not in p["purposes"] or req["recipient_id"] not in p["recipients"] or req["interface"] not in p["interfaces"]:
            raise ValueError("purpose, recipient or interface is outside the policy")
        if "*" in req["fields"] or "*" in req["datasets"]:
            raise ValueError("wildcards are refused")
        classes = set(req["data_classes"])
        if classes & set(NEVER_SHAREABLE) or not classes <= set(p["shareable_classes"]):
            raise ValueError("a data class is not shareable under the policy")
        if not (isinstance(req["max_records"], int) and 1 <= req["max_records"] <= p["max_records_cap"]):
            raise ValueError("max_records outside the policy cap")
        max_uses = req.get("max_uses", 1)
        if not (isinstance(max_uses, int) and 1 <= max_uses <= p.get("max_uses", 1)):
            raise ValueError("max_uses outside the policy cap")
        t1 = _aware(req["expires_at"])
        if t1 is None or t1 <= t0 or (t1 - t0).total_seconds() > p["max_ttl_seconds"]:
            raise ValueError("expiry must be timezone-aware, after issue, and within the policy lifetime")
        if not (isinstance(req["retention_seconds"], int) and 0 <= req["retention_seconds"] <= p["max_retention_seconds"]):
            raise ValueError("retention outside the policy limit")
        rec = {k: (tuple(v) if isinstance(v, list) else v) for k, v in req.items()}
        rec.update(issued_at=issued_at, max_uses=max_uses)
        self._issued[aid] = copy.deepcopy(rec)
        return copy.deepcopy(rec)

    def revoke(self, aid):
        if aid not in self._issued:
            raise KeyError("unknown allowance")
        self._revoked.add(aid)

    def uses(self):
        return tuple(copy.deepcopy(self._uses))

    def authorize(self, aid, request, now, consent_view):
        view = _freeze(consent_view)
        a = self._issued.get(aid)
        if a is None:
            return self._result([("allowance_exists", K.DENY, "unknown allowance")])
        ch = []
        t = _aware(now)
        ch.append(("clock", K.ALLOW if t else K.UNRESOLVED, "now must be timezone-aware"))
        if t:
            ch.append(("not_before_issue", K.ALLOW if t >= _aware(a["issued_at"]) else K.DENY, ""))
            ch.append(("not_expired", K.ALLOW if t < _aware(a["expires_at"]) else K.DENY, ""))
        ch.append(("not_revoked", K.DENY if aid in self._revoked else K.ALLOW, ""))
        for key in ("operation_id", "purpose", "recipient_id", "interface"):
            ch.append((key, K.ALLOW if request.get(key) == a[key] else K.DENY, ""))
        ds, fl, cl = set(request.get("datasets") or ()), set(request.get("fields") or ()), set(request.get("data_classes") or ())
        ch.append(("datasets", K.ALLOW if ds and ds <= set(a["datasets"]) else K.DENY, ""))
        ch.append(("fields", K.ALLOW if fl and fl <= set(a["fields"]) else K.DENY, ""))
        ch.append(("data_classes", K.ALLOW if cl and cl <= set(a["data_classes"]) and not cl & set(NEVER_SHAREABLE) else K.DENY, ""))
        mine = [u for u in self._uses if u["allowance_id"] == aid]
        recs = request.get("records")
        ch.append(("record_limit", K.ALLOW if isinstance(recs, int) and recs >= 1 and sum(u["records"] for u in mine) + recs <= a["max_records"] else K.DENY, ""))
        ch.append(("use_limit", K.ALLOW if len(mine) < a["max_uses"] else K.DENY, ""))
        for d in sorted(ds):
            c = view.get(d)
            if c is None or c.get("state") not in ("given", "withdrawn", "not_given"):
                ch.append(("consent:" + d, K.UNRESOLVED, "consent state unknown"))
            elif c["state"] != "given":
                ch.append(("consent:" + d, K.DENY, "consent is " + c["state"]))
            elif not c.get("fields"):
                ch.append(("consent:" + d, K.UNRESOLVED, "consent does not list fields"))
            else:
                ch.append(("consent:" + d, K.ALLOW if fl <= set(c["fields"]) else K.DENY, ""))
        return self._result(ch)

    @staticmethod
    def _result(checks):
        return {"classification": K.join_all(c for _, c, _ in checks), "checks": checks, "sends": False, "consent_modified": False}

    def use(self, aid, request, now, consent_view):
        res = self.authorize(aid, request, now, consent_view)
        if res["classification"] == K.ALLOW:
            self._uses.append({"allowance_id": aid, "used_at": now, "records": request["records"], "operation_id": request["operation_id"]})
        return res

    def narrow(self, aid, new_id, fields=None, datasets=None, expires_at=None, max_records=None):
        a = self._issued[aid]
        if new_id in self._issued:
            raise ValueError("allowance_id already used")
        new = copy.deepcopy(a)
        new["allowance_id"] = new_id
        if fields is not None:
            if not set(fields) <= set(a["fields"]) or not fields:
                raise LoosenError("fields may only shrink")
            new["fields"] = tuple(fields)
        if datasets is not None:
            if not set(datasets) <= set(a["datasets"]) or not datasets:
                raise LoosenError("datasets may only shrink")
            new["datasets"] = tuple(datasets)
        if expires_at is not None:
            if _aware(expires_at) is None or _aware(expires_at) > _aware(a["expires_at"]):
                raise LoosenError("expiry may only move earlier")
            new["expires_at"] = expires_at
        if max_records is not None:
            if not isinstance(max_records, int) or not 1 <= max_records <= a["max_records"]:
                raise LoosenError("record cap may only fall")
            new["max_records"] = max_records
        self._issued[new_id] = copy.deepcopy(new)
        return copy.deepcopy(new)


POLICY = {"purposes": frozenset({"eco_monitoring", "verification"}), "recipients": frozenset({"regulator_a", "lab_b"}), "interfaces": frozenset({"file_export"}),
          "max_ttl_seconds": 7 * 86400, "max_records_cap": 1000, "max_retention_seconds": 30 * 86400, "shareable_classes": ("host-released", "bounded-telemetry")}
T0 = "2026-12-23T12:00:00-07:00"
T_END = "2026-12-24T12:00:00-07:00"


def eligible():
    return Q.qualify({"id": "m", "calibration": {"status": "calibrated", "record_id": "C"}, "verification": {"status": "verified", "record_id": "V", "scope": "s"},
                      "corridor_limits": {"required_parameters": ["a"], "declared": [{"parameter": "a", "floor": 1.0, "ceiling": 2.0, "verified": True}]}})


def req(**kw):
    r = {"allowance_id": "A1", "operation_id": "OP1", "purpose": "eco_monitoring", "recipient_id": "lab_b", "interface": "file_export", "datasets": ["ds1"],
         "fields": ["f1", "f2"], "data_classes": ["host-released"], "max_records": 100, "expires_at": T_END, "retention_seconds": 86400}
    r.update(kw)
    return r


def ask(**kw):
    r = {"operation_id": "OP1", "purpose": "eco_monitoring", "recipient_id": "lab_b", "interface": "file_export", "datasets": ["ds1"], "fields": ["f1"],
         "data_classes": ["host-released"], "records": 10}
    r.update(kw)
    return r


CONSENT_OK = {"ds1": {"state": "given", "fields": ["f1", "f2", "f3"]}, "ds2": {"state": "withdrawn", "fields": []}}


class Tests(unittest.TestCase):
    def store(self):
        s = AllowanceStore(POLICY)
        s.issue(req(), eligible(), T0)
        return s

    def test_a_request_inside_scope_is_allowed_once_and_sends_nothing(self):
        s = self.store()
        r = s.use("A1", ask(), "2026-12-23T13:00:00-07:00", CONSENT_OK)
        self.assertEqual(r["classification"], K.ALLOW)
        self.assertFalse(r["sends"])
        self.assertEqual(s.use("A1", ask(), "2026-12-23T13:01:00-07:00", CONSENT_OK)["classification"], K.DENY)
        self.assertEqual(len(s.uses()), 1)

    def test_each_scope_limit_denies(self):
        later = "2026-12-23T13:00:00-07:00"
        cases = {"operation": ask(operation_id="OP2"), "purpose": ask(purpose="verification"), "recipient": ask(recipient_id="regulator_a"), "interface": ask(interface="other"),
                 "dataset": ask(datasets=["ds9"]), "field": ask(fields=["f3"]), "class": ask(data_classes=["bounded-telemetry"]), "host_local": ask(data_classes=["host-local"]),
                 "too_many_records": ask(records=101), "zero_records": ask(records=0), "empty_fields": ask(fields=[])}
        for name, rq in cases.items():
            self.assertEqual(self.store().authorize("A1", rq, later, CONSENT_OK)["classification"], K.DENY, name)

    def test_expiry_is_exclusive_and_not_renewable(self):
        s = self.store()
        self.assertEqual(s.authorize("A1", ask(), "2026-12-24T11:59:59-07:00", CONSENT_OK)["classification"], K.ALLOW)
        self.assertEqual(s.authorize("A1", ask(), T_END, CONSENT_OK)["classification"], K.DENY)
        self.assertEqual(s.authorize("A1", ask(), "2026-12-25T00:00:00-07:00", CONSENT_OK)["classification"], K.DENY)
        self.assertEqual(s.authorize("A1", ask(), "2026-12-23T11:00:00-07:00", CONSENT_OK)["classification"], K.DENY)
        with self.assertRaises(ValueError):
            s.issue(req(), eligible(), "2026-12-25T00:00:00-07:00")
        self.assertEqual(s.authorize("A1", ask(), "2026-12-24T12:00:01-07:00", CONSENT_OK)["classification"], K.DENY)

    def test_naive_clock_is_unresolved_and_unknown_allowance_is_denied(self):
        s = self.store()
        self.assertEqual(s.authorize("A1", ask(), "2026-12-23T13:00:00", CONSENT_OK)["classification"], K.UNRESOLVED)
        self.assertEqual(s.authorize("nope", ask(), T0, CONSENT_OK)["classification"], K.DENY)

    def test_revocation_denies_and_leaves_consent_untouched(self):
        s = self.store()
        before = copy.deepcopy(CONSENT_OK)
        s.revoke("A1")
        self.assertEqual(s.authorize("A1", ask(), "2026-12-23T13:00:00-07:00", CONSENT_OK)["classification"], K.DENY)
        self.assertEqual(CONSENT_OK, before)

    def test_allowance_never_widens_consent_and_unknown_consent_is_unresolved(self):
        s = AllowanceStore(POLICY)
        s.issue(req(datasets=["ds1", "ds2"], fields=["f1", "f2", "f3", "f4"]), eligible(), T0)
        now = "2026-12-23T13:00:00-07:00"
        self.assertEqual(s.authorize("A1", ask(datasets=["ds2"]), now, CONSENT_OK)["classification"], K.DENY)
        self.assertEqual(s.authorize("A1", ask(fields=["f4"]), now, CONSENT_OK)["classification"], K.DENY)
        self.assertEqual(s.authorize("A1", ask(), now, {})["classification"], K.UNRESOLVED)
        self.assertEqual(s.authorize("A1", ask(), now, {"ds1": {"state": "given"}})["classification"], K.UNRESOLVED)
        self.assertEqual(s.authorize("A1", ask(datasets=["ds1", "ds2"]), now, CONSENT_OK)["classification"], K.DENY)

    def test_authorization_never_writes_to_the_consent_view(self):
        class Raising(dict):
            def __setitem__(self, k, v):
                raise AssertionError("consent written")
            def update(self, *a, **k):
                raise AssertionError("consent written")
            def pop(self, *a, **k):
                raise AssertionError("consent written")
        view = Raising({"ds1": {"state": "given", "fields": ["f1"]}})
        before = copy.deepcopy(dict(view))
        s = self.store()
        for rq in (ask(), ask(fields=["f9"]), ask(datasets=["zz"])):
            s.authorize("A1", rq, "2026-12-23T13:00:00-07:00", view)
        s.use("A1", ask(), "2026-12-23T13:00:00-07:00", view)
        self.assertEqual(dict(view), before)
        self.assertIsInstance(_freeze(CONSENT_OK), types.MappingProxyType)
        with self.assertRaises(TypeError):
            _freeze(CONSENT_OK)["ds1"]["state"] = "x"

    def test_issuance_refusals(self):
        s = AllowanceStore(POLICY)
        bad = [dict(fields=["*"]), dict(datasets=["*"]), dict(data_classes=["host-local"]), dict(data_classes=["restricted"]), dict(max_records=1001), dict(max_uses=2),
               dict(expires_at="2027-01-05T12:00:00-07:00"), dict(expires_at="2026-12-24T12:00:00"), dict(expires_at=T0), dict(retention_seconds=10 ** 9), dict(purpose="advertising"),
               dict(recipient_id="stranger"), dict(fields=[])]
        for i, kw in enumerate(bad):
            with self.assertRaises(ValueError, msg=str(kw)):
                s.issue(req(allowance_id="X%d" % i, **kw), eligible(), T0)
        with self.assertRaises(PermissionError):
            s.issue(req(), Q.qualify({"id": "u"}), T0)
        with self.assertRaises(ValueError):
            AllowanceStore(dict(POLICY, max_ttl_seconds=None))

    def test_narrowing_only_tightens(self):
        s = self.store()
        n = s.narrow("A1", "A1n", fields=["f1"], expires_at="2026-12-23T18:00:00-07:00", max_records=5)
        self.assertEqual(n["fields"], ("f1",))
        for kw in (dict(fields=["f1", "f9"]), dict(datasets=["ds9"]), dict(expires_at="2026-12-30T00:00:00-07:00"), dict(max_records=500)):
            with self.assertRaises(LoosenError):
                s.narrow("A1", "A1x" + str(len(kw)) + str(list(kw)[0]), **kw)

    def test_random_requests_outside_scope_are_never_allowed(self):
        rng = random.Random(5)
        s = self.store()
        pool_f, pool_d = ["f1", "f2", "f3", "f9"], ["ds1", "ds2", "ds9"]
        for _ in range(500):
            fl = rng.sample(pool_f, rng.randint(1, 3))
            ds = rng.sample(pool_d, rng.randint(1, 2))
            res = s.authorize("A1", ask(fields=fl, datasets=ds, records=rng.randint(1, 150)), "2026-12-23T13:00:00-07:00", CONSENT_OK)
            if res["classification"] == K.ALLOW:
                self.assertTrue(set(fl) <= {"f1", "f2"} and set(ds) <= {"ds1"})


if __name__ == "__main__":
    unittest.main()
