# SPDX-License-Identifier: MIT OR Apache-2.0
import hashlib
import sqlite3

import pytest

from tools.forensics.incident_ledger import Ledger


def h(b: bytes) -> str:  # stand-in; the real project function is cc256
    return hashlib.blake2b(b, digest_size=32).hexdigest()


@pytest.fixture
def led(tmp_path):
    L = Ledger(str(tmp_path / "ledger.db"), h)
    yield L
    L.close()


def add(led, label="UNRESOLVED", digest=None, **kw):
    return led.append(label=label, subject_kind="system", subject_ref="host-A",
                      summary="synthetic event", source_tool="synthetic",
                      artifact_digest=digest, ts_utc="2026-12-17T00:00:00Z", **kw)


def test_round_trip_and_chain(led):
    s1 = add(led)
    s2 = add(led, "CONFIRMED", "d" * 8)
    add(led, supersedes=s1)
    assert s2 == s1 + 1 and led.verify() == []


def test_confirmed_requires_digest(led):
    with pytest.raises(ValueError):
        add(led, "CONFIRMED")


def test_append_only_triggers(led):
    add(led)
    with pytest.raises(sqlite3.DatabaseError):
        led._db.execute("UPDATE entries SET summary='x'")
    with pytest.raises(sqlite3.DatabaseError):
        led._db.execute("DELETE FROM entries")


def test_tamper_detected_when_triggers_bypassed(led):
    add(led)
    add(led)
    led._db.execute("DROP TRIGGER entries_no_update")
    led._db.execute("UPDATE entries SET summary='edited' WHERE seq=1")
    assert any("hash mismatch" in p for p in led.verify())


def test_rejects_bad_subject_and_control_chars(led):
    with pytest.raises(ValueError):
        led.append(label="UNRESOLVED", subject_kind="person", subject_ref="x",
                   summary="s", source_tool="t")
    with pytest.raises(ValueError):
        led.append(label="UNRESOLVED", subject_kind="system", subject_ref="x",
                   summary="a\x00b", source_tool="t")


def test_supersedes_must_exist(led):
    with pytest.raises(ValueError):
        add(led, supersedes=99)
