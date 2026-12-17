# SPDX-License-Identifier: MIT OR Apache-2.0
package protection.fairbounds

import rego.v1

always_permitted := {"stop", "pause", "isolate", "recover", "exit", "veto"}

prohibited_actions := {
	"hack_back", "obstruct_lawful_process", "surveil_third_party",
	"attribute_without_forensics", "score_person", "send_without_exact_approval",
}

advisory_actions := {"detect", "document", "backup", "verify_integrity", "recommend_escalation"}

consequential_actions := {"send_report", "file_complaint", "share_externally"}

valid_action if {
	is_string(input.action)
	count(input.action) > 0
	count(input.action) <= 100
}

revision_ok if input.policy_revision == data.fairbounds.current_revision

evidence_ok if input.evidence_label in {"CONFIRMED", "UNRESOLVED"}

approval_ok if {
	input.approval.host_approved == true
	is_string(input.approval.recipient)
	count(input.approval.recipient) > 0
	is_string(input.approval.contents_digest)
	count(input.approval.contents_digest) > 0
}

decision := {"effect": "ALLOW_CLASSIFICATION_ONLY", "reason": "always_permitted"} if {
	valid_action
	input.action in always_permitted
} else := {"effect": "DENY", "reason": "malformed_input"} if {
	not valid_action
} else := {"effect": "DENY", "reason": "prohibited_action"} if {
	input.action in prohibited_actions
} else := {"effect": "DENY", "reason": "stale_or_missing_policy"} if {
	not revision_ok
} else := {"effect": "ALLOW_CLASSIFICATION_ONLY", "reason": "advisory"} if {
	input.action in advisory_actions
	evidence_ok
} else := {"effect": "DENY", "reason": "missing_evidence"} if {
	input.action in advisory_actions
} else := {"effect": "ALLOW_CLASSIFICATION_ONLY", "reason": "approved_consequential"} if {
	input.action in consequential_actions
	approval_ok
} else := {"effect": "DENY", "reason": "missing_exact_approval"} if {
	input.action in consequential_actions
} else := {"effect": "DENY", "reason": "default_deny"}
