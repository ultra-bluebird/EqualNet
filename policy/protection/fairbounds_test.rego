# SPDX-License-Identifier: MIT OR Apache-2.0
package protection.fairbounds_test

import rego.v1

import data.protection.fairbounds

rev := {"fairbounds": {"current_revision": "r1"}}

test_stop_always_permitted if {
	fairbounds.decision.effect == "ALLOW_CLASSIFICATION_ONLY" with input as {"action": "stop"} with data as rev
}

test_hack_back_denied if {
	fairbounds.decision.reason == "prohibited_action" with input as {"action": "hack_back", "policy_revision": "r1"} with data as rev
}

test_stale_policy_denied if {
	fairbounds.decision.reason == "stale_or_missing_policy" with input as {"action": "detect", "policy_revision": "r0", "evidence_label": "CONFIRMED"} with data as rev
}

test_missing_evidence_denied if {
	fairbounds.decision.reason == "missing_evidence" with input as {"action": "detect", "policy_revision": "r1"} with data as rev
}

test_send_needs_exact_approval if {
	fairbounds.decision.reason == "missing_exact_approval" with input as {"action": "send_report", "policy_revision": "r1"} with data as rev
}

test_malformed_denied if {
	fairbounds.decision.reason == "malformed_input" with input as {"action": 5} with data as rev
}
