# SPDX-License-Identifier: MIT OR Apache-2.0
"""Backup manifest verification, 3-2-1 check and loss-probability estimate.

hash_fn must be the project's cc256 function (bytes -> str). Never SHA-256.
Reads whole files into memory; max_file_bytes must be supplied by the caller.
Symlinks are skipped, never followed. Records digests, never contents.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

import numpy as np

Manifest = dict[str, dict]


@dataclass(frozen=True)
class CopyInfo:
    name: str
    medium: str
    offline_or_immutable: bool


def build_manifest(root: str | Path, hash_fn: Callable[[bytes], str],
                   max_file_bytes: int) -> tuple[Manifest, int]:
    if max_file_bytes <= 0:
        raise ValueError("max_file_bytes must be positive")
    base = Path(root)
    if not base.is_dir():
        raise ValueError("root is not a directory")
    out: Manifest = {}
    skipped = 0
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames.sort()
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if p.is_symlink() or not p.is_file():
                skipped += 1
                continue
            size = p.stat().st_size
            if size > max_file_bytes:
                raise ValueError(f"file exceeds max_file_bytes: {p.name}")
            rel = p.relative_to(base).as_posix()
            out[rel] = {"bytes": size, "digest": hash_fn(p.read_bytes())}
    return out, skipped


@dataclass(frozen=True)
class Comparison:
    missing: tuple[str, ...]
    extra: tuple[str, ...]
    mismatched: tuple[str, ...]

    @property
    def identical(self) -> bool:
        return not (self.missing or self.extra or self.mismatched)


def compare_manifests(reference: Mapping[str, dict],
                      other: Mapping[str, dict]) -> Comparison:
    ref, oth = set(reference), set(other)
    mism = tuple(sorted(
        k for k in ref & oth
        if reference[k]["digest"] != other[k]["digest"]
        or reference[k]["bytes"] != other[k]["bytes"]))
    return Comparison(tuple(sorted(ref - oth)), tuple(sorted(oth - ref)), mism)


def check_3_2_1(copies: Sequence[CopyInfo]) -> dict[str, bool]:
    names = [c.name for c in copies]
    if len(set(names)) != len(names):
        raise ValueError("duplicate copy names")
    return {
        "three_copies": len(copies) >= 3,
        "two_media": len({c.medium for c in copies}) >= 2,
        "one_offline_or_immutable": any(c.offline_or_immutable for c in copies),
    }


def lambda_posterior(events: int, exposure_copy_years: float,
                     a0: float, b0: float, draws: int = 20000,
                     seed: int = 0) -> np.ndarray:
    if events < 0 or not math.isfinite(exposure_copy_years) \
            or exposure_copy_years < 0 or a0 <= 0 or b0 <= 0:
        raise ValueError("invalid counts, exposure or prior")
    rng = np.random.default_rng(seed)
    return rng.gamma(a0 + events, 1.0 / (b0 + exposure_copy_years), size=draws)


def loss_probability(lam: np.ndarray, scrub_interval_years: float,
                     copies: int,
                     interval: tuple[float, float] = (0.05, 0.95)
                     ) -> tuple[float, float, float]:
    if not math.isfinite(scrub_interval_years) or scrub_interval_years <= 0 \
            or copies < 1:
        raise ValueError("invalid interval or copy count")
    p = (1.0 - np.exp(-lam * scrub_interval_years)) ** copies
    return (float(p.mean()), float(np.quantile(p, interval[0])),
            float(np.quantile(p, interval[1])))
