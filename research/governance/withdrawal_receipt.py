#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Withdrawal, pause and disconnection receipts (object 40). [design] A receipt accounts for every requested item, separates
# verified from self-attested deletion, never claims deletion from an append-only archive, and always says what it cannot show.
# It records what a holder reported. It does not enforce anything and does not change standing or ordinary assistance.

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

DELETED_VERIFIED, DELETED_SELF_ATTESTED = "DELETED_VERIFIED", "DELETED_SELF_ATTESTED"
ACCESS_REVOKED, RETAINED_COMMITMENT = "ACCESS_REVOKED_NOT_DELETED", "RETAINED_APPEND_ONLY_COMMITMENT"
NOT_FOUND, NOT_ATTEMPTED, NO_RESPONSE = "NOT_FOUND_AT_HOLDER", "NOT_ATTEMPTED", "NO_RESPONSE_UNKNOWN"
OUTCOMES = (DELETED_VERIFIED, DELETED_SELF_ATTESTED, ACCESS_REVOKED, RETAINED_COMMITMENT, NOT_FOUND, NOT_ATTEMPTED, NO_RESPONSE)
STORES = ("MUTABLE_STORE", "APPEND_ONLY_ARCHIVE", "UNKNOWN")
ACTIONS = ("WITHDRAWAL", "DISCONNECTION", "PAUSE")
CANNOT_SHOW = ("This receipt cannot show the absence of copies at other holders, in backups, in derived records, or in trained models, "
               "and it cannot make an append-only archive forget a commitment.")
FORBIDDEN_PHRASES = ("all data deleted", "fully erased", "permanently deleted", "completely removed")


@dataclass(frozen=True)
class Item:
    item_id: str
    holder: str
    store: str
    outcome: str
    verifier_id: str = ""


def problems(requested: tuple, items: tuple, action: str, standing_effect="NONE", ordinary_assistance="CONTINUES") -> list:
    p = []
    if action not in ACTIONS:
        p.append("unknown action")
    ids = [i.item_id for i in items]
    if sorted(ids) != sorted(requested) or len(set(ids)) != len(ids):
        p.append("every requested item must appear exactly once, and nothing else")
    for i in items:
        if i.outcome not in OUTCOMES or i.store not in STORES:
            p.append(f"{i.item_id}: unknown outcome or store")
            continue
        deleted = i.outcome in (DELETED_VERIFIED, DELETED_SELF_ATTESTED)
        if i.outcome == DELETED_VERIFIED and not i.verifier_id:
            p.append(f"{i.item_id}: verified deletion needs a verifier")
        if i.outcome == DELETED_SELF_ATTESTED and i.verifier_id:
            p.append(f"{i.item_id}: a self-attested outcome cannot name a verifier")
        if deleted and i.store != "MUTABLE_STORE":
            p.append(f"{i.item_id}: deletion cannot be claimed from an append-only or unknown store")
        if i.store == "APPEND_ONLY_ARCHIVE" and i.outcome not in (RETAINED_COMMITMENT, ACCESS_REVOKED, NOT_ATTEMPTED, NO_RESPONSE):
            p.append(f"{i.item_id}: append-only items can only be retained or access-revoked")
        if i.outcome == RETAINED_COMMITMENT and i.store != "APPEND_ONLY_ARCHIVE":
            p.append(f"{i.item_id}: a retained commitment belongs to an append-only archive")
    if standing_effect != "NONE" or ordinary_assistance != "CONTINUES":
        p.append("standing and ordinary assistance cannot change")
    return p


def build_receipt(requested: tuple, items: tuple, action: str, supersedes: str = "NONE") -> dict:
    bad = problems(requested, items, action)
    if bad:
        raise ValueError("; ".join(bad))
    body = {"action": action, "items": [vars(i) for i in sorted(items, key=lambda x: x.item_id)], "supersedes": supersedes,
            "standing_effect": "NONE", "ordinary_assistance": "CONTINUES", "cannot_show": CANNOT_SHOW}
    rid = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"receipt_id": rid, **body}


def summary(receipt: dict) -> str:
    counts = {}
    for i in receipt["items"]:
        counts[i["outcome"]] = counts.get(i["outcome"], 0) + 1
    parts = [f"{n} {k}" for k, n in sorted(counts.items())]
    unverified = sum(counts.get(k, 0) for k in (DELETED_SELF_ATTESTED, NO_RESPONSE, NOT_ATTEMPTED))
    text = f"Action {receipt['action']}: " + "; ".join(parts) + "."
    if unverified:
        text += f" {unverified} item(s) are self-attested, unanswered, or not attempted, so they are not verified."
    return text + " " + receipt["cannot_show"] + " Your standing and ordinary assistance are unchanged."


def run_checks() -> list:
    req = ("a", "b", "c")
    good = (Item("a", "holderX", "MUTABLE_STORE", DELETED_VERIFIED, "auditor-1"), Item("b", "holderY", "MUTABLE_STORE", DELETED_SELF_ATTESTED),
            Item("c", "archive", "APPEND_ONLY_ARCHIVE", RETAINED_COMMITMENT))
    out = [("a complete, honest receipt validates", problems(req, good, "WITHDRAWAL") == [])]
    out.append(("an omitted, extra or duplicate item is refused", problems(req, good[:2], "WITHDRAWAL") != [] and problems(req, good + (good[0],), "WITHDRAWAL") != []))
    out.append(("verified deletion needs a verifier and self-attestation cannot borrow one",
                problems(("a",), (Item("a", "h", "MUTABLE_STORE", DELETED_VERIFIED),), "WITHDRAWAL") != []
                and problems(("a",), (Item("a", "h", "MUTABLE_STORE", DELETED_SELF_ATTESTED, "v"),), "WITHDRAWAL") != []))
    out.append(("deletion cannot be claimed from an append-only or unknown store",
                problems(("a",), (Item("a", "h", "APPEND_ONLY_ARCHIVE", DELETED_VERIFIED, "v"),), "WITHDRAWAL") != []
                and problems(("a",), (Item("a", "h", "UNKNOWN", DELETED_SELF_ATTESTED),), "WITHDRAWAL") != []))
    r = build_receipt(req, good, "WITHDRAWAL")
    out.append(("every summary states what the receipt cannot show and avoids absolute deletion language",
                CANNOT_SHOW in summary(r) and not any(f in summary(r).lower() for f in FORBIDDEN_PHRASES)))
    allv = build_receipt(("a",), (Item("a", "h", "MUTABLE_STORE", DELETED_VERIFIED, "v"),), "WITHDRAWAL")
    out.append(("even a fully verified receipt keeps the limits sentence", CANNOT_SHOW in summary(allv) and "not verified" not in summary(allv)))
    out.append(("unverified items are named as such", "not verified" in summary(r)))
    out.append(("standing and ordinary assistance are fixed, and tampering is refused", r["standing_effect"] == "NONE" and problems(req, good, "WITHDRAWAL", "REDUCED") != []
                and problems(req, good, "WITHDRAWAL", "NONE", "PAUSED") != []))
    fix = build_receipt(req, (good[0], good[1], Item("c", "archive", "APPEND_ONLY_ARCHIVE", ACCESS_REVOKED)), "WITHDRAWAL", supersedes=r["receipt_id"])
    out.append(("a correction supersedes the earlier receipt without altering it", fix["supersedes"] == r["receipt_id"] and fix["receipt_id"] != r["receipt_id"]
                and build_receipt(req, good, "WITHDRAWAL")["receipt_id"] == r["receipt_id"]))
    out.append(("a receipt carries no label, risk, or reason fields", not any(w in k for k in r for w in ("label", "risk", "reason")) and
                not any(w in k for i in r["items"] for k in i for w in ("label", "risk", "reason"))))
    out.append(("pause and disconnection use the same accounting", build_receipt(("a",), (Item("a", "h", "MUTABLE_STORE", ACCESS_REVOKED),), "PAUSE")["action"] == "PAUSE"))
    return out


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
