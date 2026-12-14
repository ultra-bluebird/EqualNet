"""Advisory model of an affected-node quorum with real signatures, key rotation and revocation, for any number of nodes.

Design proposal. Ed25519 signing comes from the external `cryptography` library. This checks the logic of who must
sign, not any real key ceremony, and it holds no real key.
Affected. A proposal carries a typed effect for each node: none, resources, habitat, rights or obligations. The binding
set is every node with an effect other than none, every node the proposal did not mention (omission never excludes a node),
and every node that files an affected claim, with its own stated impact, before commit close. A claim is a voluntary
self-description and is not second-guessed here. The cost is a possible veto by a mistaken or abusive claim, which this
model reports and does not hide: execution is held, never replaced by a substitute rule.
Shares. A share is a signature by a node over the proposal hash, the hash of the binding set, the node, the key and the
attested time. Execution needs a valid share from every binding node and the clock at or after the published execution time.
Keys. A node holds epochs, each with a validity interval. A new epoch is enrolled by a message signed by a key that is
valid at the announcement and takes effect at least a notice period later, so an overlap exists and no rotation halts a
node. A key is revoked from a compromise time by a message signed by another valid key of the same node. A share is valid
when its key is valid at the share's attested time. A node with no valid key at the execution time cannot sign, which is
reported as a halt risk, and a node with exactly one valid key is a single point of failure.
Direction. More binding nodes means more consent is needed and a higher stall risk. Fewer valid keys per node means a
higher halt risk.

Usage:
  python affectednodes.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import hashlib
import random
import sys
from dataclasses import dataclass, replace
from typing import Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

SEED = 20261213
FOREVER = 2 ** 62
IMPACTS = ("none", "resources", "habitat", "rights", "obligations")
NOTICE_MS = 3_600_000


def raw(public: Ed25519PublicKey) -> bytes:
    return public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def verify(public: bytes, signature: bytes, message: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, message)
        return True
    except (InvalidSignature, ValueError):
        return False


@dataclass(frozen=True)
class Epoch:
    key_id: str
    public: bytes
    valid_from: int
    valid_until: int = FOREVER
    compromised_from: Optional[int] = None


def valid_at(epoch: Epoch, t: int) -> bool:
    return epoch.valid_from <= t < epoch.valid_until and (epoch.compromised_from is None or t < epoch.compromised_from)


def keys_at(registry: dict, node: str, t: int) -> list:
    return [e for e in registry.get(node, ()) if valid_at(e, t)]


def enroll_message(node, key_id, public, valid_from) -> bytes:
    return f"enroll|{node}|{key_id}|{public.hex()}|{valid_from}".encode()


def revoke_message(node, key_id, compromise_from) -> bytes:
    return f"revoke|{node}|{key_id}|{compromise_from}".encode()


def enroll(registry: dict, node: str, epoch: Epoch, announced: int, signer_id: str, signature: bytes) -> dict:
    signer = next((e for e in keys_at(registry, node, announced) if e.key_id == signer_id), None)
    if signer is None or not verify(signer.public, signature, enroll_message(node, epoch.key_id, epoch.public, epoch.valid_from)):
        raise ValueError("the enrolment is not signed by a key that is valid at the announcement")
    if epoch.valid_from < announced + NOTICE_MS or any(e.key_id == epoch.key_id for e in registry.get(node, ())):
        raise ValueError("the new key needs the notice period and a new identifier")
    return {**registry, node: tuple(registry.get(node, ())) + (epoch,)}


def revoke(registry: dict, node: str, key_id: str, compromise_from: int, announced: int, signer_id: str, signature: bytes) -> dict:
    signer = next((e for e in keys_at(registry, node, announced) if e.key_id == signer_id), None)
    if signer is None or signer_id == key_id or compromise_from > announced or not verify(signer.public, signature, revoke_message(node, key_id, compromise_from)):
        raise ValueError("a revocation is signed by another valid key of the same node and cannot lie in the future")
    return {**registry, node: tuple(replace(e, compromised_from=min(compromise_from, e.compromised_from or FOREVER)) if e.key_id == key_id else e for e in registry[node])}


def binding_set(nodes, effects: dict, claims: dict, commit_close: int) -> tuple:
    if any(v not in IMPACTS for v in effects.values()) or any(v[0] not in IMPACTS or v[0] == "none" for v in claims.values()):
        raise ValueError("effects and claims use the listed impact classes, and a claim states a real impact")
    chosen = {n for n in nodes if effects.get(n, "undeclared") not in ("none",)}
    chosen |= {n for n, (_, filed) in claims.items() if n in nodes and filed <= commit_close}
    return tuple(sorted(chosen))


def binding_hash(binding) -> str:
    return hashlib.sha256("|".join(sorted(binding)).encode()).hexdigest()


def share_message(proposal: str, binding: tuple, node: str, key_id: str, attested: int) -> bytes:
    return f"{proposal}|{binding_hash(binding)}|{node}|{key_id}|{attested}".encode()


def make_share(private: Ed25519PrivateKey, proposal, binding, node, key_id, attested) -> dict:
    return {"node": node, "key_id": key_id, "attested": attested, "sig": private.sign(share_message(proposal, binding, node, key_id, attested))}


def share_ok(registry: dict, share: dict, proposal: str, binding: tuple) -> bool:
    epoch = next((e for e in registry.get(share["node"], ()) if e.key_id == share["key_id"]), None)
    return epoch is not None and valid_at(epoch, share["attested"]) and verify(epoch.public, share["sig"], share_message(proposal, binding, share["node"], share["key_id"], share["attested"]))


def can_execute(registry: dict, binding: tuple, shares, proposal: str, now: int, execute_time: int) -> tuple:
    if now < execute_time:
        return False, "before the execution time"
    signed = {s["node"] for s in shares if s["node"] in binding and share_ok(registry, s, proposal, binding)}
    missing = sorted(set(binding) - signed)
    return (not missing), ("all binding nodes have signed" if not missing else f"held, missing shares from {missing}")


def halt_risk(registry: dict, binding, at: int) -> dict:
    return {n: ("cannot sign" if not keys_at(registry, n, at) else "single key" if len(keys_at(registry, n, at)) == 1 else "ok") for n in binding}


class World:
    def __init__(self, names, rng):
        self.private = {}
        self.registry = {}
        for n in names:
            key = Ed25519PrivateKey.generate()
            self.private[(n, "k1")] = key
            self.registry[n] = (Epoch("k1", raw(key.public_key()), 0),)

    def add_key(self, node, key_id, valid_from, announced, signer_id="k1"):
        key = Ed25519PrivateKey.generate()
        pub = raw(key.public_key())
        message = enroll_message(node, key_id, pub, valid_from)
        self.registry = enroll(self.registry, node, Epoch(key_id, pub, valid_from), announced, signer_id, self.private[(node, signer_id)].sign(message))
        self.private[(node, key_id)] = key

    def revoke_key(self, node, key_id, compromise_from, announced, signer_id):
        self.registry = revoke(self.registry, node, key_id, compromise_from, announced, signer_id, self.private[(node, signer_id)].sign(revoke_message(node, key_id, compromise_from)))

    def share(self, node, key_id, proposal, binding, attested):
        return make_share(self.private[(node, key_id)], proposal, binding, node, key_id, attested)


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    rng = random.Random(SEED)
    nodes = ["earth", "mars", "moon", "ceres"]
    w = World(nodes, rng)
    close, execute, now = 1_000_000, 5_000_000, 5_000_000
    effects = {"earth": "none", "mars": "habitat", "moon": "resources", "ceres": "none"}
    binding = binding_set(nodes, effects, {}, close)
    expect("only nodes with an effect are binding when every node is declared", binding == ("mars", "moon"))
    expect("a node the proposal does not mention is binding, so omission never excludes it", binding_set(nodes, {"earth": "none", "mars": "habitat", "moon": "none"}, {}, close) == ("ceres", "mars"))
    expect("a claim filed before commit close adds a node, and a late claim does not", binding_set(nodes, effects, {"ceres": ("rights", 900_000)}, close) == ("ceres", "mars", "moon") and binding_set(nodes, effects, {"ceres": ("rights", 1_100_000)}, close) == ("mars", "moon"))
    expect("a claim of no impact and an unknown class are refused", all(_raises(c) for c in (lambda: binding_set(nodes, effects, {"ceres": ("none", 1)}, close), lambda: binding_set(nodes, {"mars": "wealth"}, {}, close))))
    prop = hashlib.sha256(b"proposal").hexdigest()
    both = [w.share("mars", "k1", prop, binding, 900_000), w.share("moon", "k1", prop, binding, 950_000)]
    expect("execution needs every binding share and the execution time", can_execute(w.registry, binding, both, prop, now, execute)[0] and not can_execute(w.registry, binding, both[:1], prop, now, execute)[0] and not can_execute(w.registry, binding, both, prop, execute - 1, execute)[0])
    expect("a share from a node that is not binding does not help", not can_execute(w.registry, binding, both[:1] + [w.share("earth", "k1", prop, binding, 900_000)], prop, now, execute)[0])
    forged = dict(w.share("moon", "k1", prop, binding, 950_000), node="moon", sig=w.private[("mars", "k1")].sign(share_message(prop, binding, "moon", "k1", 950_000)))
    expect("a share signed by another node's key is rejected", not share_ok(w.registry, forged, prop, binding))
    swapped = binding_set(nodes, effects, {"ceres": ("rights", 900_000)}, close)
    expect("a share signed over a different binding set is rejected", not share_ok(w.registry, both[0], prop, swapped))
    expect("a share for another proposal is rejected", not share_ok(w.registry, both[0], hashlib.sha256(b"other").hexdigest(), binding))
    expect("a share with a changed attested time is rejected", not share_ok(w.registry, dict(both[0], attested=both[0]["attested"] + 1), prop, binding))
    w.add_key("mars", "k2", valid_from=4_700_000, announced=1_000_000)
    old_share, new_share = w.share("mars", "k1", prop, binding, 1_500_000), w.share("mars", "k2", prop, binding, 4_800_000)
    expect("a rotation mid-vote leaves both keys valid in the overlap and a share by either counts", share_ok(w.registry, old_share, prop, binding) and share_ok(w.registry, new_share, prop, binding))
    expect("a share by the new key before it starts is rejected", not share_ok(w.registry, w.share("mars", "k2", prop, binding, 1_500_000), prop, binding))
    expect("an enrolment without the notice period, with a bad signature or under a reused identifier is refused", all(_raises(c) for c in (lambda: w.add_key("moon", "kx", valid_from=1_000_100, announced=1_000_000), lambda: enroll(w.registry, "moon", Epoch("ky", b"\x00" * 32, 9_000_000), 1_000_000, "k1", b"\x00" * 64), lambda: w.add_key("mars", "k2", valid_from=9_000_000, announced=1_000_000))))
    w.add_key("moon", "k2", valid_from=4_700_000, announced=1_000_000)
    w.revoke_key("moon", "k1", compromise_from=3_000_000, announced=5_000_000, signer_id="k2")
    before, after = w.share("moon", "k1", prop, binding, 2_900_000), w.share("moon", "k1", prop, binding, 3_100_000)
    expect("after a revocation the share attested before the compromise time stays valid and later ones do not", share_ok(w.registry, before, prop, binding) and not share_ok(w.registry, after, prop, binding))
    resign = w.share("moon", "k2", prop, binding, 4_800_000)
    expect("the node signs with its standby key and execution still goes ahead, with no halt", can_execute(w.registry, binding, [w.share("mars", "k2", prop, binding, 4_800_000), resign], prop, now, execute)[0])
    expect("a revocation signed by the revoked key, or dated in the future, is refused", all(_raises(c) for c in (lambda: revoke(w.registry, "moon", "k2", 1, 5_000_000, "k2", w.private[("moon", "k2")].sign(revoke_message("moon", "k2", 1))), lambda: w.revoke_key("moon", "k2", 9_000_000, 5_000_000, "k1"))))
    solo = World(["a", "b", "c"], rng)
    expect("with one key each, every node is reported as a single point of failure", set(halt_risk(solo.registry, ("a", "b", "c"), 3_000_000).values()) == {"single key"})
    solo.add_key("a", "k2", valid_from=4_700_000, announced=1_000_000)
    expect("a standby key lifts one node out of single-key risk and leaves the others in it", halt_risk(solo.registry, ("a", "b", "c"), 5_000_000) == {"a": "ok", "b": "single key", "c": "single key"})
    solo.revoke_key("a", "k1", 4_900_000, 5_000_000, "k2")
    expect("after revoking the old key the node is down to one key again", halt_risk(solo.registry, ("a",), 6_000_000)["a"] == "single key")
    solo2 = World(["a", "b"], rng)
    solo2.registry = {**solo2.registry, "a": (replace(solo2.registry["a"][0], compromised_from=100),)}
    expect("a node with no valid key at the execution time is reported as unable to sign, and execution is held", halt_risk(solo2.registry, ("a", "b"), 5_000_000)["a"] == "cannot sign" and not can_execute(solo2.registry, ("a", "b"), [solo2.share("b", "k1", prop, ("a", "b"), 10)], prop, 5_000_000, 5_000_000)[0])
    bad = 0
    for _ in range(200):
        count = rng.randrange(3, 8)
        names = [f"n{i}" for i in range(count)]
        world = World(names, rng)
        effs = {n: rng.choice(IMPACTS) for n in names if rng.random() < 0.8}
        claims = {n: ("rights", rng.randrange(0, 2_000_000)) for n in names if rng.random() < 0.2}
        bset = binding_set(names, effs, claims, close)
        signers = [n for n in names if rng.random() < 0.7]
        shares = [world.share(n, "k1", prop, bset, rng.randrange(0, 1_000_000)) for n in signers]
        rng.shuffle(shares)
        expected = set(bset) <= set(signers)
        got = can_execute(world.registry, bset, shares, prop, execute, execute)[0]
        monotone = set(binding_set(names, effs, {}, close)) <= set(bset)
        bad += not (got == expected and monotone)
    expect("200 random node sets of 3 to 7: execution holds exactly when every binding node signed, claims only add nodes, share order is irrelevant", bad == 0, f"{bad} failures")
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
