# SPDX-License-Identifier: MIT OR Apache-2.0
"""Legal claim register and delayed-notice window calculator.

Informational only. Not legal advice. The statutory reference values are
citations to 18 U.S.C. 3103a, recorded in policy/protection/legal-process-reference.aln
(proposed). Whether any window applies to a given person is a question for counsel.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

LABELS = ("law", "evidence", "inference", "counsel_input_needed")
STATUTE_DEFAULT_INITIAL_DAYS = 30      # 18 U.S.C. 3103a(b)(3)
STATUTE_EXTENSION_GUIDE_DAYS = 90      # 18 U.S.C. 3103a(c)


@dataclass(frozen=True)
class LegalClaim:
    claim_id: str
    text: str
    label: str
    source_ref: str


def validate_claim(c: LegalClaim) -> None:
    if c.label not in LABELS:
        raise ValueError("unknown label")
    for name in ("claim_id", "text", "source_ref"):
        v = getattr(c, name)
        if not isinstance(v, str) or not v.strip() or len(v) > 600:
            raise ValueError(f"invalid {name}")


SEED_CLAIMS = (
    LegalClaim("rule41-b6", "Rule 41(b)(6) permits a remote-access warrant when media location is concealed "
               "by technological means, or in a 1030(a)(5) investigation of protected computers damaged "
               "without authorization in five or more districts.", "law",
               "https://www.law.cornell.edu/rules/frcrmp/rule_41"),
    LegalClaim("rule41-f3", "Rule 41(f)(3) allows delayed notice only if the delay is authorized by statute.",
               "law", "https://www.law.cornell.edu/rules/frcrmp/rule_41"),
    LegalClaim("usc3103a-b3", "Delayed notice must be given within a reasonable period not exceeding 30 days "
               "after execution, or on a later date certain if the facts justify a longer delay.", "law",
               "https://www.law.cornell.edu/uscode/text/18/3103a"),
    LegalClaim("usc3103a-c", "Extensions require good cause and an updated showing; each should be 90 days or "
               "less unless the facts justify longer.", "law",
               "https://www.law.cornell.edu/uscode/text/18/3103a"),
    LegalClaim("rule41-g", "Rule 41(g) lets a person aggrieved by an unlawful search and seizure, or by "
               "deprivation of property, move for return, filed in the district where the property was seized.",
               "law", "https://www.law.cornell.edu/rules/frcrmp/rule_41"),
    LegalClaim("rule41-g-fit", "Whether 41(g) fits a remote copy of data and how to request notice are open.",
               "counsel_input_needed", "counsel"),
)


@dataclass(frozen=True)
class NoticeWindow:
    executed: date
    due_dates: tuple[date, ...]
    flags: tuple[str, ...]


def notice_timeline(executed: date, initial_days: int,
                    extension_days: tuple[int, ...] = ()) -> NoticeWindow:
    if not isinstance(initial_days, int) or initial_days <= 0:
        raise ValueError("initial_days must be a positive integer")
    if any((not isinstance(e, int)) or e <= 0 for e in extension_days):
        raise ValueError("extensions must be positive integers")
    flags = []
    if initial_days > STATUTE_DEFAULT_INITIAL_DAYS:
        flags.append("initial period exceeds the 30-day statutory default; "
                     "a later date certain needs a factual justification: ask counsel for the basis")
    if any(e > STATUTE_EXTENSION_GUIDE_DAYS for e in extension_days):
        flags.append("an extension exceeds the 90-day guide; ask counsel for the basis")
    due = executed + timedelta(days=initial_days)
    dues = [due]
    for e in extension_days:
        due = due + timedelta(days=e)
        dues.append(due)
    return NoticeWindow(executed, tuple(dues), tuple(flags))
