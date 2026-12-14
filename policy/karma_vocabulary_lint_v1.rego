# SPDX-License-Identifier: MIT OR Apache-2.0
# Karma vocabulary lint, Rego mirror of the Python reference. Proposed; not run
# (OPA was not installed where this was written). Expect to fix syntax on the first run.
package pnex.karma_lint

import rego.v1

results := [decide(c.kind, c.text) | some c in input.cases]

norm(text) := trim_space(regex.replace(text, `[ \t\n\r\f\v]+`, " "))

decide(kind, text) := ["deny", "malformed"] if {
	regex.match(`[^\x00-\x7f]`, text)
} else := ["deny", "malformed"] if {
	norm(text) == ""
} else := ["deny", "malformed"] if {
	count(norm(text)) > data.lint.max_length
} else := statement(norm(text)) if {
	kind == "statement"
} else := field(norm(text)) if {
	kind == "field"
} else := use(norm(text)) if {
	kind == "use"
} else := ["deny", "malformed"]

lower_np(n) := trim_suffix(lower(n), ".") if {
	endswith(lower(n), ".")
} else := lower(n)

first_phrase(t) := data.lint.forbidden_phrases[min(idxs)] if {
	idxs := {i | some i, ph in data.lint.forbidden_phrases; contains(t, ph)}
	count(idxs) > 0
}

grammar_ok(t) if {
	some s in data.lint.subjects
	some v in data.lint.verbs
	some o in data.lint.objects
	t in {concat(" ", [s, v, o]), concat(" ", [s, v, o, data.lint.scope])}
}

host_view_ok(t) if {
	pre := "the host may read "
	suf := " without control"
	startswith(t, pre)
	endswith(t, suf)
	count(t) > count(pre) + count(suf)
	regex.match(`^[a-z0-9_]+$`, trim_suffix(trim_prefix(t, pre), suf))
}

statement(n) := ["deny", concat("", ["forbidden_phrase:", first_phrase(lower_np(n))])] if {
	first_phrase(lower_np(n))
} else := ["allow", "ok"] if {
	grammar_ok(lower_np(n))
} else := ["allow", "ok"] if {
	host_view_ok(lower_np(n))
} else := ["deny", "not_in_grammar"]

field(n) := field_ns(n, data.lint.namespace_deed, data.lint.deed_types) if {
	startswith(n, concat("", [data.lint.namespace_deed, "."]))
} else := field_ns(n, data.lint.namespace_risk, data.lint.risk_types) if {
	startswith(n, concat("", [data.lint.namespace_risk, "."]))
} else := ["deny", "malformed"]

field_rest(n, ns) := substring(n, count(ns) + 1, -1)

field_ns(n, ns, types) := ["deny", "malformed"] if {
	not regex.match(`^[a-z][a-z0-9_]*: [a-z_]+$`, field_rest(n, ns))
} else := ["deny", "forbidden_identifier"] if {
	ns == data.lint.namespace_deed
	ident := split(field_rest(n, ns), ": ")[0]
	some part in data.lint.forbidden_identifier_parts
	contains(ident, part)
} else := ["deny", "numeric_type_in_deed_namespace"] if {
	ns == data.lint.namespace_deed
	split(field_rest(n, ns), ": ")[1] in data.lint.numeric_types
} else := ["deny", "type_not_allowed_for_namespace"] if {
	not split(field_rest(n, ns), ": ")[1] in types
} else := ["allow", "ok"]

use_body(n) := substring(n, 4, count(n) - 5) if {
	startswith(n, "use ")
	endswith(n, ";")
}

has_rest(b) if {
	i := indexof(b, " effect ")
	i >= 0
	count(b) > i + 8
}

use_kind(n) := substring(b, 0, indexof(b, " effect ")) if {
	b := use_body(n)
	has_rest(b)
} else := use_body(n)

use_toks(n) := split(substring(b, indexof(b, " effect ") + 8, -1), " ") if {
	b := use_body(n)
	has_rest(b)
}

use_effect(n) := use_toks(n)[0] if {
	use_toks(n)
} else := "none"

use_needs(n) if {
	count(use_toks(n)) == 2
}

use_wellformed(n) if {
	b := use_body(n)
	not has_rest(b)
	not contains(b, " effect")
	regex.match(`^[a-z_]+$`, use_kind(n))
}

use_wellformed(n) if {
	toks := use_toks(n)
	count(toks) <= 2
	toks[0] in data.lint.effects
	count(toks) == 1
	regex.match(`^[a-z_]+$`, use_kind(n))
}

use_wellformed(n) if {
	toks := use_toks(n)
	count(toks) == 2
	toks[0] in data.lint.effects
	toks[1] == "needs_host_authority"
	regex.match(`^[a-z_]+$`, use_kind(n))
}

use(n) := ["deny", "malformed"] if {
	not use_wellformed(n)
} else := ["deny", concat("", ["forbidden_use:", use_kind(n)])] if {
	use_kind(n) in data.lint.forbidden_uses
} else := ["deny", "use_not_listed"] if {
	not use_kind(n) in data.lint.allowed_uses
} else := ["deny", "host_authority_required"] if {
	use_effect(n) in data.lint.effects_needing_authority
	not use_needs(n)
} else := ["allow", "ok"]
