# SPDX-License-Identifier: MIT OR Apache-2.0
import hashlib
import random
import tempfile
from pathlib import Path

import pytest

from tools.forensics.shell_load_baseline import (
    Run, ThresholdUnresolved, fit_rho, fractional_factorial, main_effects,
    manifest, permutation_p, require_declared)


def synthetic_runs(b0=0.02, b1=1e-6, b2=0.05, b3=0.0, seed=1):
    rng = random.Random(seed)
    runs = []
    for i in range(24):
        n = rng.choice([1_000, 10_000, 50_000, 100_000])
        x = i % 2
        rho = b0 + b1 * n + b2 * x + b3 * x * n + rng.gauss(0, 0.002)
        runs.append(Run(f"r{i}", n, x, rho * 100.0, 100.0))
    return runs


def test_intercept_shift_not_slope_change():
    fit = fit_rho(synthetic_runs())
    t = dict(zip(fit.names, fit.t))
    assert abs(t["b2_ext_shift"]) > 5
    assert abs(t["b3_ext_slope_change"]) < 3


def test_design_is_balanced_and_orthogonal():
    d = fractional_factorial()
    assert len(d) == 8
    for k in d[0]:
        assert sum(r[k] for r in d) == 0


def test_main_effect_recovers_dominant_factor():
    d = fractional_factorial()
    y = [10 + 3 * r["C_hardware"] for r in d]
    eff = main_effects(d, y)
    assert eff["C_hardware"] == pytest.approx(6.0)
    assert abs(eff["B_profile"]) < 1e-9


def test_permutation_detects_association():
    flags = [0] * 10 + [1] * 10
    vals = [1.0] * 10 + [5.0] * 10
    r, p = permutation_p(vals, flags, iters=500)
    assert r > 0.9 and p < 0.05


def test_unresolved_threshold_blocks():
    with pytest.raises(ThresholdUnresolved):
        require_declared({"hang_lag_s": {"status": "UNRESOLVED"}}, "hang_lag_s")


def test_rejects_degenerate_input():
    with pytest.raises(ValueError):
        fit_rho(synthetic_runs()[:3])


def test_manifest_uses_injected_hash():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "a.bin"
        p.write_bytes(b"synthetic")
        m = manifest([p], lambda b: hashlib.blake2b(b).hexdigest())  # stand-in
        assert m[0]["bytes"] == 9
