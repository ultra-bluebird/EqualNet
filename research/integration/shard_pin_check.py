#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Integration pin checker (object 49). [design] An ALN or Lua shard carries an integration block with a pinned upstream revision, a
# SHA-256 of its own bytes, provenance and review evidence. A consistent pin shows that the bytes match the hash. It does not show that
# the content was reviewed, correct, safe or approved, and it grants no authority. A file cannot hold the commit id of the commit that
# contains it, so pinned_inputs_revision names the upstream material the shard was derived from, and the shard's own commit is recorded
# outside it, in an append-only manifest, at publication.

from __future__ import annotations

import hashlib
import re

REQUIRED = ("pinned_inputs_revision", "content_sha256", "hash_rule", "provenance_ref", "review_status", "reviewer_role", "review_date",
            "review_evidence_ref", "independent_review", "approval_to_publish", "scope", "data_class", "retention")
HASH_RULE = "sha256_of_utf8_bytes_with_content_sha256_value_replaced_by_64_zeros_and_newlines_as_LF"
HEX = re.compile(r"^[0-9a-f]+$")
FIELD = re.compile(r'^\s*([a-z_0-9]+)\s*[:=]\s*"([^"]*)"\s*,?\s*$')
ZERO = "0" * 64


def block(text: str):
    lines = text.replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        if "@INTEGRATION_PIN" in line or "M.integration" in line:
            depth, fields = 0, {}
            for j in range(i, len(lines)):
                depth += lines[j].count("{") - lines[j].count("}")
                m = FIELD.match(lines[j])
                if m:
                    fields[m.group(1)] = m.group(2)
                if j > i and depth <= 0:
                    return fields
            return fields
    return None


def content_hash(text: str) -> str:
    norm = text.replace("\r\n", "\n")
    norm = re.sub(r'(content_sha256\s*[:=]\s*")[0-9a-fA-F]{64}(")', r"\g<1>" + ZERO + r"\g<2>", norm)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def seal(text: str) -> str:
    h = content_hash(text)
    return re.sub(r'(content_sha256\s*[:=]\s*")[0-9a-fA-F]{64}(")', r"\g<1>" + h + r"\g<2>", text.replace("\r\n", "\n"))


def check(text: str) -> dict:
    f = block(text)
    if f is None:
        return {"status": "NOT_PINNED", "problems": ["no integration block"], "review_state": "NONE"}
    problems = [f"missing: {k}" for k in REQUIRED if k not in f or not f[k].strip()]
    rev = f.get("pinned_inputs_revision", "")
    if rev and not (len(rev) in (40, 64) and HEX.match(rev)):
        problems.append("pinned_inputs_revision must be 40 or 64 lowercase hex digits")
    sha = f.get("content_sha256", "")
    if sha and not (len(sha) == 64 and HEX.match(sha)):
        problems.append("content_sha256 must be 64 lowercase hex digits")
    if f.get("hash_rule") and f["hash_rule"] != HASH_RULE:
        problems.append("hash_rule is not the declared rule")
    if f.get("independent_review") not in (None, "yes", "no"):
        problems.append("independent_review must be yes or no")
    if f.get("approval_to_publish") not in (None, "none", "recorded"):
        problems.append("approval_to_publish must be none or recorded")
    if problems:
        return {"status": "INCOMPLETE", "problems": problems, "review_state": "UNKNOWN"}
    if content_hash(text) != sha:
        return {"status": "HASH_MISMATCH", "problems": ["bytes do not match content_sha256"], "review_state": "UNKNOWN"}
    state = "INDEPENDENTLY_REVIEWED" if f["independent_review"] == "yes" else "NOT_INDEPENDENTLY_REVIEWED"
    return {"status": "PINNED_CONSISTENT", "problems": [], "review_state": state, "publish": f["approval_to_publish"]}


def _aln(rev="a" * 40, review="no", approval="none") -> str:
    return ('@SHARD "DEMO" {\n  @meta { version: "1.0.0" }\n  @INTEGRATION_PIN {\n'
            f'    pinned_inputs_revision: "{rev}"\n    content_sha256: "{ZERO}"\n    hash_rule: "{HASH_RULE}"\n    provenance_ref: "history/demo-1"\n'
            f'    review_status: "draft"\n    reviewer_role: "local_human_reviewer"\n    review_date: "2026-12-23"\n    review_evidence_ref: "notes/demo-review"\n'
            f'    independent_review: "{review}"\n    approval_to_publish: "{approval}"\n    scope: "synthetic"\n    data_class: "none"\n    retention: "none"\n  }}\n}}\n')


def _lua(rev="b" * 64) -> str:
    return ('local M = {}\nM.integration = {\n'
            f'  pinned_inputs_revision = "{rev}",\n  content_sha256 = "{ZERO}",\n  hash_rule = "{HASH_RULE}",\n  provenance_ref = "history/demo-2",\n'
            '  review_status = "draft",\n  reviewer_role = "local_human_reviewer",\n  review_date = "2026-12-23",\n  review_evidence_ref = "notes/demo-review-2",\n'
            '  independent_review = "yes",\n  approval_to_publish = "recorded",\n  scope = "synthetic",\n  data_class = "none",\n  retention = "none",\n}\nreturn M\n')


def run_checks() -> list:
    out = []
    a, l = seal(_aln()), seal(_lua())
    out.append(("a sealed ALN shard is consistent and a sealed Lua shard is consistent", check(a)["status"] == "PINNED_CONSISTENT" and check(l)["status"] == "PINNED_CONSISTENT"))
    out.append(("one changed byte is a hash mismatch", check(a.replace("1.0.0", "1.0.1"))["status"] == "HASH_MISMATCH" and check(l.replace("synthetic", "synthetiC"))["status"] == "HASH_MISMATCH"))
    out.append(("a consistent pin still reports that review was not independent", check(a)["review_state"] == "NOT_INDEPENDENTLY_REVIEWED" and check(a)["publish"] == "none"
                and check(l)["review_state"] == "INDEPENDENTLY_REVIEWED"))
    out.append(("a malformed revision or a missing field is incomplete, not consistent",
                check(seal(_aln(rev="a" * 39)))["status"] == "INCOMPLETE" and check(a.replace('    review_evidence_ref: "notes/demo-review"\n', ""))["status"] == "INCOMPLETE"))
    out.append(("a shard with no integration block is not pinned", check('@SHARD "X" { @meta { version: "1.0.0" } }')["status"] == "NOT_PINNED" and check("local M = {}\nreturn M\n")["status"] == "NOT_PINNED"))
    out.append(("line endings do not change the hash", check(a.replace("\n", "\r\n"))["status"] == "PINNED_CONSISTENT"))
    out.append(("an unknown approval value is refused", check(seal(_aln(approval="maybe")))["status"] == "INCOMPLETE"))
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
