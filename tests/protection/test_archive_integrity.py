# SPDX-License-Identifier: MIT OR Apache-2.0
import hashlib
import os

import pytest

from tools.protection.archive_integrity import (
    CopyInfo, build_manifest, check_3_2_1, compare_manifests,
    lambda_posterior, loss_probability)

MAXB = 1_000_000


def h(b: bytes) -> str:  # stand-in; the real project function is cc256
    return hashlib.blake2b(b, digest_size=32).hexdigest()


def make_tree(root, files):
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def test_identical_copies_compare_clean(tmp_path):
    files = {"a.txt": b"one", "sub/b.txt": b"two"}
    make_tree(tmp_path / "ref", files)
    make_tree(tmp_path / "cpy", files)
    r, _ = build_manifest(tmp_path / "ref", h, MAXB)
    c, _ = build_manifest(tmp_path / "cpy", h, MAXB)
    assert compare_manifests(r, c).identical


def test_detects_corruption_missing_and_extra(tmp_path):
    make_tree(tmp_path / "ref", {"a": b"1", "b": b"2"})
    make_tree(tmp_path / "cpy", {"a": b"X", "c": b"3"})
    r, _ = build_manifest(tmp_path / "ref", h, MAXB)
    c, _ = build_manifest(tmp_path / "cpy", h, MAXB)
    cmp = compare_manifests(r, c)
    assert cmp.mismatched == ("a",) and cmp.missing == ("b",) \
        and cmp.extra == ("c",)


def test_symlink_skipped_and_size_cap(tmp_path):
    make_tree(tmp_path / "ref", {"a": b"1"})
    os.symlink(tmp_path / "ref" / "a", tmp_path / "ref" / "link")
    m, skipped = build_manifest(tmp_path / "ref", h, MAXB)
    assert list(m) == ["a"] and skipped == 1
    with pytest.raises(ValueError):
        build_manifest(tmp_path / "ref", h, 0)
    make_tree(tmp_path / "big", {"f": b"x" * 10})
    with pytest.raises(ValueError):
        build_manifest(tmp_path / "big", h, 5)


def test_three_two_one():
    ok = [CopyInfo("a", "ssd", False), CopyInfo("b", "hdd", False),
          CopyInfo("c", "tape", True)]
    assert all(check_3_2_1(ok).values())
    bad = [CopyInfo("a", "ssd", False), CopyInfo("b", "ssd", False)]
    r = check_3_2_1(bad)
    assert not r["three_copies"] and not r["two_media"] \
        and not r["one_offline_or_immutable"]
    with pytest.raises(ValueError):
        check_3_2_1([CopyInfo("a", "x", True), CopyInfo("a", "y", True)])


def test_more_copies_lower_loss_probability():
    lam = lambda_posterior(2, 100.0, a0=1.0, b0=1.0)
    p2 = loss_probability(lam, 0.5, 2)[0]
    p3 = loss_probability(lam, 0.5, 3)[0]
    assert p3 < p2


def test_input_validation():
    with pytest.raises(ValueError):
        lambda_posterior(-1, 10.0, 1.0, 1.0)
    with pytest.raises(ValueError):
        loss_probability(lambda_posterior(0, 10.0, 1.0, 1.0), 0.0, 3)
