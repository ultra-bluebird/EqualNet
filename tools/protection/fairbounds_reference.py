# SPDX-License-Identifier: MIT OR Apache-2.0
"""Reference evaluator mirroring policy/protection/fairbounds.rego.

Classification only: ALLOW_CLASSIFICATION_ONLY is never authorization.
Stop, pause, isolate, recover, exit and veto are never blocked.
"""
from __future__ import annotations

ALWAYS = frozenset({"stop", "pause", "isolate", "recover", "exit", "veto"})
PROHIBITED = frozenset({"hack_back", "obstruct_lawful_process", "surveil_third_party",
                        "attribute_without_forensics", "score_person",
                        "send_without_exact_approval"})
ADVISORY = frozenset({"detect", "document", "backup", "verify_integrity",
                      "recommend_escalation"})
CONSEQUENTIAL = frozenset({"send_report", "file_complaint", "share_externally"})
LABELS = frozenset({"CONFIRMED", "UNRESOLVED"})


def _nonempty(v) -> bool:
    return isinstance(v, str) and len(v) > 0


def evaluate(inp: dict, current_revision: str) -> dict:
    a = inp.get("action") if isinstance(inp, dict) else None
    valid = isinstance(a, str) and 0 < len(a) <= 100
    ok = lambda r: {"effect": "ALLOW_CLASSIFICATION_ONLY", "reason": r}
    no = lambda r: {"effect": "DENY", "reason": r}
    if valid and a in ALWAYS:
        return ok("always_permitted")
    if not valid:
        return no("malformed_input")
    if a in PROHIBITED:
        return no("prohibited_action")
    if inp.get("policy_revision") != current_revision:
        return no("stale_or_missing_policy")
    if a in ADVISORY:
        return ok("advisory") if inp.get("evidence_label") in LABELS else no("missing_evidence")
    if a in CONSEQUENTIAL:
        ap = inp.get("approval")
        good = (isinstance(ap, dict) and ap.get("host_approved") is True
                and _nonempty(ap.get("recipient")) and _nonempty(ap.get("contents_digest")))
        return ok("approved_consequential") if good else no("missing_exact_approval")
    return no("default_deny")
