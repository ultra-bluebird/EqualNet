# SPDX-License-Identifier: MIT OR Apache-2.0
"""Append-only, hash-chained incident ledger (SQLite).

hash_fn must be the project's cc256 function (bytes -> str). Never SHA-256.
Stores artifact digests only, never artifact contents. Subjects are systems,
artifacts, processes or networks, never persons.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Callable

LABELS = ("CONFIRMED", "UNRESOLVED")
SUBJECT_KINDS = ("system", "artifact", "process", "network")
GENESIS = "GENESIS"
DOMAIN = b"incident-ledger/v1\x00"
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries(
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  ts_utc TEXT NOT NULL,
  label TEXT NOT NULL CHECK(label IN ('CONFIRMED','UNRESOLVED')),
  subject_kind TEXT NOT NULL
    CHECK(subject_kind IN ('system','artifact','process','network')),
  subject_ref TEXT NOT NULL,
  summary TEXT NOT NULL,
  artifact_digest TEXT,
  source_tool TEXT NOT NULL,
  supersedes INTEGER,
  prev_hash TEXT NOT NULL,
  entry_hash TEXT NOT NULL UNIQUE
);
CREATE TRIGGER IF NOT EXISTS entries_no_update BEFORE UPDATE ON entries
BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER IF NOT EXISTS entries_no_delete BEFORE DELETE ON entries
BEGIN SELECT RAISE(ABORT, 'append-only'); END;
"""

_FIELDS = ("ts_utc", "label", "subject_kind", "subject_ref", "summary",
           "artifact_digest", "source_tool", "supersedes")


def canonical(record: dict) -> bytes:
    body = {k: record[k] for k in _FIELDS}
    return json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")


def chain_hash(hash_fn: Callable[[bytes], str], prev: str, record: dict) -> str:
    return hash_fn(DOMAIN + prev.encode("ascii") + b"\x00" + canonical(record))


class Ledger:
    def __init__(self, path: str, hash_fn: Callable[[bytes], str]):
        self._hash = hash_fn
        self._db = sqlite3.connect(path, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    def append(self, *, label: str, subject_kind: str, subject_ref: str,
               summary: str, source_tool: str, artifact_digest: str | None = None,
               supersedes: int | None = None, ts_utc: str | None = None) -> int:
        if label not in LABELS:
            raise ValueError("bad label")
        if subject_kind not in SUBJECT_KINDS:
            raise ValueError("bad subject_kind")
        for name, val in (("subject_ref", subject_ref), ("summary", summary),
                          ("source_tool", source_tool)):
            if not isinstance(val, str) or not val or len(val) > 500 \
                    or _CTRL.search(val):
                raise ValueError(f"invalid {name}")
        if label == "CONFIRMED" and not artifact_digest:
            raise ValueError("CONFIRMED requires artifact_digest")
        ts = ts_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rec = {"ts_utc": ts, "label": label, "subject_kind": subject_kind,
               "subject_ref": subject_ref, "summary": summary,
               "artifact_digest": artifact_digest, "source_tool": source_tool,
               "supersedes": supersedes}
        self._db.execute("BEGIN IMMEDIATE")
        try:
            last = self._db.execute(
                "SELECT seq, entry_hash FROM entries ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            prev = last["entry_hash"] if last else GENESIS
            if supersedes is not None:
                ok = self._db.execute(
                    "SELECT 1 FROM entries WHERE seq=?", (supersedes,)).fetchone()
                if not ok:
                    raise ValueError("supersedes refers to a missing entry")
            h = chain_hash(self._hash, prev, rec)
            cur = self._db.execute(
                "INSERT INTO entries(ts_utc,label,subject_kind,subject_ref,"
                "summary,artifact_digest,source_tool,supersedes,prev_hash,"
                "entry_hash) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ts, label, subject_kind, subject_ref, summary, artifact_digest,
                 source_tool, supersedes, prev, h))
            self._db.execute("COMMIT")
            return int(cur.lastrowid)
        except Exception:
            self._db.execute("ROLLBACK")
            raise

    def verify(self) -> list[str]:
        """Return a list of problems. Empty means the chain is intact."""
        problems: list[str] = []
        prev = GENESIS
        last_seq = 0
        for row in self._db.execute("SELECT * FROM entries ORDER BY seq"):
            r = dict(row)
            if r["seq"] <= last_seq:
                problems.append(f"seq order at {r['seq']}")
            if r["prev_hash"] != prev:
                problems.append(f"broken link at {r['seq']}")
            if r["supersedes"] is not None and r["supersedes"] >= r["seq"]:
                problems.append(f"bad supersedes at {r['seq']}")
            if chain_hash(self._hash, r["prev_hash"], r) != r["entry_hash"]:
                problems.append(f"hash mismatch at {r['seq']}")
            prev = r["entry_hash"]
            last_seq = r["seq"]
        return problems

    def rows(self) -> list[dict]:
        return [dict(r) for r in
                self._db.execute("SELECT * FROM entries ORDER BY seq")]
