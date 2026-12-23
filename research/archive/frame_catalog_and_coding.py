#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Message frame catalog with size budgets, restricted canonical payloads, and shard-level erasure coding.
# Labels: [established] standard construction, [assumption], [design] proposal.
# Payloads use integers, strings, and lists only, with ASCII keys and no floats. For that subset the output
# follows RFC 8785 key ordering and serialization [assumption: not cross-checked against another implementation].
# Budgets are caller inputs. Project invariants: a warning never changes standing, and a decline is terminal
# unless its own sender withdraws it.

from __future__ import annotations

import hashlib
import json
import random
import struct

# ---------------------------------------------------------------- GF(256) and Cauchy erasure code

_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def gf_mul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def gf_inv(a: int) -> int:
    if a == 0:
        raise ZeroDivisionError("zero has no inverse")
    return _EXP[255 - _LOG[a]]


def _cauchy(k: int, m: int) -> list:
    if k < 1 or m < 0 or k + m > 255:
        raise ValueError("need k >= 1, m >= 0, k + m <= 255")
    return [[gf_inv(j ^ (m + i)) for i in range(k)] for j in range(m)]


def erasure_encode(data: bytes, k: int, m: int) -> list:
    # Systematic: shards 0..k-1 hold the data, shards k..k+m-1 hold parity. Any k shards recover the data.
    size = max(1, -(-len(data) // k))
    padded = data + bytes(size * k - len(data))
    shards = [padded[i * size:(i + 1) * size] for i in range(k)]
    mat = _cauchy(k, m)
    for j in range(m):
        row = bytearray(size)
        for i in range(k):
            c = mat[j][i]
            src = shards[i]
            for b in range(size):
                row[b] ^= gf_mul(c, src[b])
        shards.append(bytes(row))
    return shards


def erasure_decode(available: dict, k: int, m: int, original_length: int) -> bytes:
    if len(available) < k:
        raise ValueError("fewer than k shards")
    chosen = sorted(available)[:k]
    size = len(available[chosen[0]])
    mat = _cauchy(k, m)
    rows = []
    for idx in chosen:
        rows.append([1 if c == idx else 0 for c in range(k)] if idx < k else list(mat[idx - k]))
    inv = [[1 if r == c else 0 for c in range(k)] for r in range(k)]
    for col in range(k):
        pivot = next((r for r in range(col, k) if rows[r][col]), None)
        if pivot is None:
            raise ValueError("singular selection")
        rows[col], rows[pivot] = rows[pivot], rows[col]
        inv[col], inv[pivot] = inv[pivot], inv[col]
        p = gf_inv(rows[col][col])
        rows[col] = [gf_mul(p, v) for v in rows[col]]
        inv[col] = [gf_mul(p, v) for v in inv[col]]
        for r in range(k):
            if r != col and rows[r][col]:
                f = rows[r][col]
                rows[r] = [a ^ gf_mul(f, b) for a, b in zip(rows[r], rows[col])]
                inv[r] = [a ^ gf_mul(f, b) for a, b in zip(inv[r], inv[col])]
    out = bytearray()
    for i in range(k):
        piece = bytearray(size)
        for pos, idx in enumerate(chosen):
            c = inv[i][pos]
            if c:
                src = available[idx]
                for b in range(size):
                    piece[b] ^= gf_mul(c, src[b])
        out += piece
    return bytes(out[:original_length])


# ---------------------------------------------------------------- shard container

SHARD_MAGIC = b"SH"


def pack_shard(frame_id: bytes, k: int, m: int, index: int, total_length: int, body: bytes) -> bytes:
    head = SHARD_MAGIC + struct.pack(">BBBB", 1, k, m, index) + frame_id + struct.pack(">I", total_length)
    return head + body + hashlib.sha256(head + body).digest()[:8]


def unpack_shard(blob: bytes):
    # Returns None when the shard fails its integrity tag. A corrupted shard counts as an erasure.
    if len(blob) < 24 or blob[:2] != SHARD_MAGIC:
        return None
    if hashlib.sha256(blob[:-8]).digest()[:8] != blob[-8:]:
        return None
    ver, k, m, index = struct.unpack(">BBBB", blob[2:6])
    if ver != 1:
        return None
    return {"k": k, "m": m, "index": index, "frame_id": blob[6:14],
            "total_length": struct.unpack(">I", blob[14:18])[0], "body": blob[18:-8]}


def make_shards(frame_bytes: bytes, k: int, m: int) -> list:
    frame_id = hashlib.sha256(frame_bytes).digest()[:8]
    return [pack_shard(frame_id, k, m, i, len(frame_bytes), s) for i, s in enumerate(erasure_encode(frame_bytes, k, m))]


def recover_frame(blobs: list):
    good = [u for u in (unpack_shard(b) for b in blobs) if u]
    if not good:
        return None, "NO_VALID_SHARDS"
    best = {}
    for u in good:
        best.setdefault((u["frame_id"], u["k"], u["m"], u["total_length"]), {})[u["index"]] = u["body"]
    key, avail = max(best.items(), key=lambda kv: len(kv[1]))
    frame_id, k, m, length = key
    if len(avail) < k:
        return None, "TOO_FEW_VALID_SHARDS"
    data = erasure_decode(avail, k, m, length)
    if hashlib.sha256(data).digest()[:8] != frame_id:
        return None, "RECOVERED_DATA_MISMATCH"
    return data, "OK"


# ---------------------------------------------------------------- canonical payloads

def canonical_payload(obj: dict) -> bytes:
    def check(v):
        if isinstance(v, bool) or isinstance(v, float):
            raise ValueError("floats and booleans are not allowed in payloads")
        if isinstance(v, int) or isinstance(v, str):
            return
        if isinstance(v, list):
            for x in v:
                check(x)
            return
        raise ValueError(f"unsupported value type {type(v).__name__}")
    for key, val in obj.items():
        if not (isinstance(key, str) and key.isascii()):
            raise ValueError("payload keys must be ASCII strings")
        check(val)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def parse_payload(raw: bytes) -> dict:
    def no_float(s):
        raise ValueError("float in payload")

    def pairs(items):
        keys = [k for k, _ in items]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate key")
        return dict(items)
    obj = json.loads(raw.decode("utf-8"), parse_float=no_float, parse_constant=no_float, object_pairs_hook=pairs)
    if not isinstance(obj, dict) or canonical_payload(obj) != raw:
        raise ValueError("payload is not in canonical form")
    return obj


# ---------------------------------------------------------------- frame catalog

CLAIM, LEDGER_SUMMARY, WARNING, TREATY_EPOCH, DECLINE = 1, 2, 3, 4, 5
HEX32 = "hex32"

CATALOG = {
    CLAIM: ("CLAIM", {"claim_id": "int", "subject_commitment": HEX32, "valid_from_s": "int", "valid_until_s": "int",
                      "resource_band": "int", "noninterference_refs": "hex32_list", "standing_terms_ref": HEX32}),
    LEDGER_SUMMARY: ("LEDGER_SUMMARY", {"ledger_commitment": HEX32, "entry_count": "int", "period_start_s": "int",
                                        "period_end_s": "int", "band_values": "int_list"}),
    WARNING: ("WARNING", {"warning_id": "int", "subject_node": HEX32, "evidence_commitment": HEX32,
                          "observed_from_s": "int", "observed_until_s": "int", "standing_effect": "str"}),
    TREATY_EPOCH: ("TREATY_EPOCH", {"treaty_id": "int", "terms_commitment": HEX32, "effective_from_s": "int",
                                    "valid_until_s": "int", "signatory_commitments": "hex32_list", "dispute_path_ref": HEX32}),
    DECLINE: ("DECLINE", {"decline_id": "int", "scope_commitment": HEX32, "action": "str", "declared_at_s": "int"}),
}


def _is_hex32(v) -> bool:
    return isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def _kind_ok(kind: str, v) -> bool:
    if kind == "int":
        return isinstance(v, int) and not isinstance(v, bool) and v >= 0
    if kind == "str":
        return isinstance(v, str) and 0 < len(v) <= 64
    if kind == HEX32:
        return _is_hex32(v)
    if kind == "hex32_list":
        return isinstance(v, list) and len(v) <= 64 and all(_is_hex32(x) for x in v)
    if kind == "int_list":
        return isinstance(v, list) and len(v) <= 64 and all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in v)
    return False


def validate_payload(type_code: int, payload: dict, budget_bytes: dict) -> list:
    if type_code not in CATALOG:
        return ["unknown frame type"]
    name, fields = CATALOG[type_code]
    problems = [f"missing field {f}" for f in fields if f not in payload]
    problems += [f"unknown field {f}" for f in payload if f not in fields]
    problems += [f"bad value for {f}" for f, kind in fields.items() if f in payload and not _kind_ok(kind, payload[f])]
    if type_code not in budget_bytes:
        problems.append("no size budget supplied for this type")
    elif len(canonical_payload(payload)) > budget_bytes[type_code]:
        problems.append("payload exceeds its size budget")
    if type_code == WARNING and payload.get("standing_effect") != "none":
        problems.append("a warning must state standing_effect = none")
    if type_code == DECLINE and payload.get("action") not in ("decline", "withdraw_decline"):
        problems.append("action must be decline or withdraw_decline")
    for a, b in (("valid_from_s", "valid_until_s"), ("period_start_s", "period_end_s"),
                 ("observed_from_s", "observed_until_s"), ("effective_from_s", "valid_until_s")):
        if a in payload and b in payload and isinstance(payload[a], int) and isinstance(payload[b], int) and payload[a] > payload[b]:
            problems.append(f"{a} is after {b}")
    return problems


FRAME_MAGIC = b"FR"
_HEADER = struct.Struct(">2sBBH16sQQI")


def encode_frame(type_code: int, schema_version: int, sender_id: bytes, sequence: int, epoch_s: int,
                 payload: dict, budget_bytes: dict) -> bytes:
    problems = validate_payload(type_code, payload, budget_bytes)
    if problems:
        raise ValueError("; ".join(problems))
    if len(sender_id) != 16:
        raise ValueError("sender_id must be 16 bytes")
    body = canonical_payload(payload)
    head = _HEADER.pack(FRAME_MAGIC, 1, type_code, schema_version, sender_id, sequence, epoch_s, len(body))
    return head + body + hashlib.sha256(head + body).digest()


def decode_frame(blob: bytes, budget_bytes: dict) -> dict:
    if len(blob) < _HEADER.size + 32:
        raise ValueError("frame too short")
    if hashlib.sha256(blob[:-32]).digest() != blob[-32:]:
        raise ValueError("frame digest mismatch")
    magic, ver, type_code, schema, sender, seq, epoch, length = _HEADER.unpack(blob[:_HEADER.size])
    if magic != FRAME_MAGIC or ver != 1 or _HEADER.size + length + 32 != len(blob):
        raise ValueError("bad frame header")
    payload = parse_payload(blob[_HEADER.size:_HEADER.size + length])
    problems = validate_payload(type_code, payload, budget_bytes)
    if problems:
        raise ValueError("; ".join(problems))
    return {"type": type_code, "schema_version": schema, "sender": sender, "sequence": seq,
            "epoch_s": epoch, "payload": payload}


def stored_bits(frame_bytes: bytes, k: int, m: int) -> int:
    return sum(len(s) for s in make_shards(frame_bytes, k, m)) * 8


def effective_declines(frames: list) -> set:
    # A decline holds until the same sender, in a later sequence, withdraws it for the same scope.
    # Frames from any other sender cannot lift it [design: project invariant].
    state = {}
    for f in sorted((f for f in frames if f["type"] == DECLINE), key=lambda f: (f["sender"], f["sequence"])):
        key = (f["sender"], f["payload"]["scope_commitment"])
        state[key] = f["payload"]["action"] == "decline"
    return {key for key, active in state.items() if active}


def run_checks() -> list:
    out = []
    out.append(("every nonzero field element has an inverse", all(gf_mul(a, gf_inv(a)) == 1 for a in range(1, 256))))
    rng = random.Random(3)
    data = bytes(rng.randrange(256) for _ in range(777))
    k, m = 5, 3
    shards = erasure_encode(data, k, m)
    ok_all = True
    for _ in range(40):
        keep = sorted(rng.sample(range(k + m), k))
        ok_all &= erasure_decode({i: shards[i] for i in keep}, k, m, len(data)) == data
    out.append(("any k of k+m shards recover the data", ok_all))
    out.append(("fewer than k shards is refused", _raises(lambda: erasure_decode({i: shards[i] for i in range(k - 1)}, k, m, len(data)))))
    out.append(("a short input round trips", erasure_decode({i: s for i, s in enumerate(erasure_encode(b"x", 3, 2)) if i in (1, 3, 4)}, 3, 2, 1) == b"x"))

    blobs = make_shards(data, k, m)
    damaged = [bytearray(b) for b in blobs]
    for i in (0, 4, 6):
        damaged[i][30] ^= 0xFF
    rec, status = recover_frame([bytes(b) for b in damaged])
    out.append(("three corrupted shards are detected and the frame is recovered", rec == data and status == "OK"))
    for i in (1,):
        damaged[i][31] ^= 0x01
    rec, status = recover_frame([bytes(b) for b in damaged])
    out.append(("more damage than parity is refused", rec is None and status == "TOO_FEW_VALID_SHARDS"))
    out.append(("an unrelated blob is ignored", recover_frame([b"junk" * 20])[1] == "NO_VALID_SHARDS"))

    budget = {CLAIM: 2048, LEDGER_SUMMARY: 1024, WARNING: 1024, TREATY_EPOCH: 2048, DECLINE: 512}
    h = "ab" * 32
    sender = bytes(range(16))
    samples = {
        CLAIM: {"claim_id": 1, "subject_commitment": h, "valid_from_s": 10, "valid_until_s": 20, "resource_band": 2,
                "noninterference_refs": [h], "standing_terms_ref": h},
        LEDGER_SUMMARY: {"ledger_commitment": h, "entry_count": 40, "period_start_s": 0, "period_end_s": 9, "band_values": [1, 2, 3]},
        WARNING: {"warning_id": 7, "subject_node": h, "evidence_commitment": h, "observed_from_s": 1, "observed_until_s": 2,
                  "standing_effect": "none"},
        TREATY_EPOCH: {"treaty_id": 3, "terms_commitment": h, "effective_from_s": 5, "valid_until_s": 50,
                       "signatory_commitments": [h, h], "dispute_path_ref": h},
        DECLINE: {"decline_id": 9, "scope_commitment": h, "action": "decline", "declared_at_s": 4},
    }
    round_ok = True
    for t, p in samples.items():
        f = decode_frame(encode_frame(t, 1, sender, 1, 100, p, budget), budget)
        round_ok &= f["payload"] == p and f["type"] == t
    out.append(("every frame type round trips", round_ok))
    out.append(("each frame fits a few hundred bytes to a few kilobits",
                all(len(encode_frame(t, 1, sender, 1, 100, p, budget)) * 8 < 8 * 2048 for t, p in samples.items())))
    good = encode_frame(CLAIM, 1, sender, 1, 100, samples[CLAIM], budget)
    flipped = bytearray(good)
    flipped[40] ^= 1
    out.append(("a changed frame fails its digest", _raises(lambda: decode_frame(bytes(flipped), budget))))
    out.append(("floats are rejected", _raises(lambda: canonical_payload({"a": 1.5}))))
    out.append(("duplicate keys are rejected", _raises(lambda: parse_payload(b'{"a":1,"a":2}'))))
    out.append(("non-canonical payload is rejected", _raises(lambda: parse_payload(b'{"b": 1,"a":2}'))))
    out.append(("unknown field is reported", "unknown field extra" in validate_payload(CLAIM, {**samples[CLAIM], "extra": 1}, budget)))
    out.append(("missing field is reported", any("missing field" in p for p in validate_payload(CLAIM, {"claim_id": 1}, budget))))
    out.append(("a warning must not change standing",
                "a warning must state standing_effect = none" in validate_payload(WARNING, {**samples[WARNING], "standing_effect": "suspend"}, budget)))
    out.append(("budget violation is reported", "payload exceeds its size budget" in validate_payload(CLAIM, samples[CLAIM], {**budget, CLAIM: 50})))
    out.append(("missing budget is reported", "no size budget supplied for this type" in validate_payload(CLAIM, samples[CLAIM], {})))
    out.append(("reversed interval is reported", "valid_from_s is after valid_until_s" in validate_payload(CLAIM, {**samples[CLAIM], "valid_from_s": 99}, budget)))
    size = len(good)
    bits = stored_bits(good, 5, 3)
    out.append(("stored size is at least (k+m)/k times the frame", bits >= size * 8 * 8 / 5))

    def frame(sender_id, seq, action):
        p = {**samples[DECLINE], "action": action}
        return decode_frame(encode_frame(DECLINE, 1, sender_id, seq, 100 + seq, p, budget), budget)
    a, b = bytes(16), bytes([1] * 16)
    held = effective_declines([frame(a, 1, "decline")])
    out.append(("a decline holds", len(held) == 1))
    out.append(("another sender's withdrawal does not lift it", len(effective_declines([frame(a, 1, "decline"), frame(b, 2, "withdraw_decline")])) == 1))
    out.append(("the sender's own later withdrawal lifts it", len(effective_declines([frame(a, 1, "decline"), frame(a, 2, "withdraw_decline")])) == 0))
    out.append(("a later decline after withdrawal holds again",
                len(effective_declines([frame(a, 1, "decline"), frame(a, 2, "withdraw_decline"), frame(a, 3, "decline")])) == 1))
    return out


def _raises(fn) -> bool:
    try:
        fn()
    except (ValueError, UnicodeDecodeError):
        return True
    return False


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    budget = {CLAIM: 2048, LEDGER_SUMMARY: 1024, WARNING: 1024, TREATY_EPOCH: 2048, DECLINE: 512}
    h = "ab" * 32
    print("SIZES (budgets are illustrative caller inputs)")
    ex = {CLAIM: {"claim_id": 1, "subject_commitment": h, "valid_from_s": 10, "valid_until_s": 20, "resource_band": 2,
                  "noninterference_refs": [h], "standing_terms_ref": h},
          DECLINE: {"decline_id": 9, "scope_commitment": h, "action": "decline", "declared_at_s": 4}}
    for t, p in ex.items():
        fr = encode_frame(t, 1, bytes(16), 1, 100, p, budget)
        print(f"  {CATALOG[t][0]}: frame {len(fr)} bytes, stored with 5+3 shards {stored_bits(fr, 5, 3)} bits")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
