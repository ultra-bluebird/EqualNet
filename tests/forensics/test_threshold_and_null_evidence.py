# SPDX-License-Identifier: MIT OR Apache-2.0
import pytest

from tools.forensics.null_evidence import beta_params, posterior_h6
from tools.forensics.threshold_baseline import (
    fixed_percent_limit, imr_limits, quantile_limit, rule_rates,
    synthetic_series)

MIN = 20


def test_chart_beats_fixed_percent_on_noisy_metric():
    base = synthetic_series(200, 10.0, 2.0, 1)
    healthy = synthetic_series(2000, 10.0, 2.0, 2)
    shifted = synthetic_series(2000, 16.0, 2.0, 3)
    lo, hi = imr_limits(base, k=3.0, min_samples=MIN)
    fixed = fixed_percent_limit(base, pct=10.0, min_samples=MIN)
    fa_c, det_c = rule_rates(lambda v: v > hi, healthy, shifted)
    fa_f, det_f = rule_rates(lambda v: v > fixed, healthy, shifted)
    assert fa_c < fa_f and det_c > 0.5


def test_quantile_ci_brackets_estimate():
    est, lo, hi = quantile_limit(synthetic_series(300, 5, 1, 4), 0.99, MIN)
    assert lo <= est <= hi


def test_rejects_short_or_nonfinite_baseline():
    with pytest.raises(ValueError):
        imr_limits([1.0, 2.0, 3.0], k=3.0, min_samples=MIN)
    with pytest.raises(ValueError):
        imr_limits([float("nan")] * 30, k=3.0, min_samples=MIN)


def test_unfalsifiable_case_leaves_prior_unchanged():
    a, b = beta_params(8, 2, 1.0, 1.0)
    p = posterior_h6(0.2, a, b, 5, evasion_f=1.0, fp_rate=0.0)
    assert p.mean == pytest.approx(0.2)


def test_evidence_lowers_posterior_when_not_evading():
    a, b = beta_params(8, 2, 1.0, 1.0)
    p = posterior_h6(0.2, a, b, 5, evasion_f=0.0, fp_rate=0.0)
    assert p.hi < 0.2


def test_input_validation():
    with pytest.raises(ValueError):
        posterior_h6(0.0, 2, 2, 3, 0.1, 0.0)
    with pytest.raises(ValueError):
        posterior_h6(0.2, 2, 2, 3, 1.5, 0.0)
