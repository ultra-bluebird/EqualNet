"""Advisory error propagation for measuring a residual fraction near 1e-3.

Design proposal. All masses and limits below are the supplied illustration and are made up. This computes what
they imply and what would have to be true for a residual fraction of 1e-3 to be resolved. It measures nothing, and
real recovery, blank and matrix data are missing.

Direct measurement. The mass found in the whole sample matrix is c * V * (M / m), with c the concentration at the
limit of quantification, V the digest volume, M the matrix mass and m the aliquot mass. Dividing by the dose and by
the recovery R gives the quantification limit as a fraction of dose. By the common convention that the limit of
quantification is ten standard deviations of the blank, the standard deviation at the limit is a tenth of it, so
the relative precision at a fraction f is loq / (10 f). Recovery adds its own relative spread in quadrature.
Mass balance by difference. With excreted fraction E measured to relative error e, the remaining fraction 1 - E has
absolute uncertainty E e. Resolving a target f at k standard deviations needs e no larger than f / (k E).
Particle counts. Sampling a number N of particles in an aliquot has relative spread 1 / sqrt(N).
Spike recovery design. To estimate recovery with relative half-width h from replicates of relative spread s, use
n >= (z s / h)^2 replicates in the real stool matrix, from independent sources.

Usage:
  python residualmeasurecheck.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import math
import sys

DOSE_UG = 1000.0
STOOL_G = 150.0
ALIQUOT_G = 0.5
DIGEST_ML = 10.0
SUPPLIED_LOQ = 4.5e-4
TARGET = 1e-3
RECOVERIES = (1.0, 0.8, 0.6, 0.5, 0.3)
ASSUMED_RECOVERY_SD = 0.15


def positive(*values) -> None:
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("values must be finite and positive")


def loq_fraction(c_loq_ug_per_ml: float, digest_ml: float, stool_g: float, aliquot_g: float, dose_ug: float, recovery: float) -> float:
    positive(c_loq_ug_per_ml, digest_ml, stool_g, aliquot_g, dose_ug, recovery)
    if recovery > 1 or aliquot_g > stool_g:
        raise ValueError("recovery must be at most 1 and the aliquot at most the matrix")
    return c_loq_ug_per_ml * digest_ml * (stool_g / aliquot_g) / (dose_ug * recovery)


def implied_loq_concentration() -> float:
    return SUPPLIED_LOQ * DOSE_UG / (DIGEST_ML * (STOOL_G / ALIQUOT_G))


def relative_precision(fraction: float, loq: float, recovery_sd: float) -> float:
    positive(fraction, loq)
    if recovery_sd < 0 or not math.isfinite(recovery_sd):
        raise ValueError("recovery spread must be finite and not negative")
    return math.hypot(loq / (10 * fraction), recovery_sd)


def balance_uncertainty(excreted: float, relative_error: float) -> float:
    if not (0 < excreted < 1) or relative_error < 0 or not math.isfinite(relative_error):
        raise ValueError("excreted must be in (0, 1) and the relative error finite and not negative")
    return excreted * relative_error


def required_relative_error(target: float, excreted: float, sigmas: float) -> float:
    positive(target, sigmas)
    if not 0 < excreted < 1:
        raise ValueError("excreted must be in (0, 1)")
    return target / (sigmas * excreted)


def spikes_needed(relative_sd: float, half_width: float, z: float = 1.96) -> int:
    positive(relative_sd, half_width, z)
    return math.ceil((z * relative_sd / half_width) ** 2)


def particles(mass_ug: float, diameter_nm: float, density_g_cm3: float) -> float:
    positive(mass_ug, diameter_nm, density_g_cm3)
    volume_cm3 = math.pi / 6 * (diameter_nm * 1e-7) ** 3
    return mass_ug * 1e-6 / (density_g_cm3 * volume_cm3)


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    c = implied_loq_concentration()
    print(f"the supplied limit of 4.5e-4 implies a quantification limit of {c:.2e} ug per mL in the digest ({c * 1000:.2f} ug per L)")
    print(f"recovery | LOQ as fraction of dose | 1e-3 over LOQ | relative precision at 1e-3 | with recovery spread {ASSUMED_RECOVERY_SD}")
    rows = {}
    for r in RECOVERIES:
        loq = loq_fraction(c, DIGEST_ML, STOOL_G, ALIQUOT_G, DOSE_UG, r)
        rows[r] = loq
        print(f"{r} | {loq:.2e} | {TARGET / loq:.2f} | {loq / (10 * TARGET):.3f} | {relative_precision(TARGET, loq, ASSUMED_RECOVERY_SD):.3f}")
    print("excreted | relative error | uncertainty in the remainder | multiple of 1e-3 | error needed to resolve 1e-3 at 3 sigma")
    for excreted in (0.99, 0.999):
        for error in (0.05, 0.01, 0.001):
            u = balance_uncertainty(excreted, error)
            print(f"{excreted} | {error} | {u:.2e} | {u / TARGET:.1f} | {required_relative_error(TARGET, excreted, 3):.2e}")
    print("relative spread of recovery | replicate spikes for a half-width of 5% | 10%")
    for sd in (0.10, 0.15, 0.20, 0.30):
        print(f"{sd} | {spikes_needed(sd, 0.05)} | {spikes_needed(sd, 0.10)}")
    n = particles(1.0, 20.0, 19.3)
    print(f"1 ug of 20 nm gold (19.3 g per cm3) is about {n:.2e} particles, so counting spread is {1 / math.sqrt(n):.1e}")
    expect("the supplied illustration gives 4.5e-4 at full recovery", abs(rows[1.0] - SUPPLIED_LOQ) < 1e-12)
    expect("the quantification limit scales as one over recovery", all(abs(rows[r] * r - SUPPLIED_LOQ) < 1e-12 for r in RECOVERIES))
    expect("a residual of 1e-3 is only 2.2 times the limit at full recovery and is at the limit at recovery 0.45", abs(TARGET / rows[1.0] - 2.222) < 1e-3 and abs(loq_fraction(c, DIGEST_ML, STOOL_G, ALIQUOT_G, DOSE_UG, 0.45) - TARGET) < 1e-12)
    expect("mass balance with 99% excreted and 5% error gives 0.0495, about 50 times 1e-3", abs(balance_uncertainty(0.99, 0.05) - 0.0495) < 1e-12 and abs(balance_uncertainty(0.99, 0.05) / TARGET - 49.5) < 1e-9)
    expect("resolving 1e-3 at 3 sigma by difference needs a relative error near 3.4e-4", abs(required_relative_error(TARGET, 0.99, 3) - 3.367e-4) < 1e-6)
    expect("35 replicate spikes give a 5% half-width at a 15% spread", spikes_needed(0.15, 0.05) == 35)
    expect("one microgram of 20 nm gold is about 1.2e10 particles", abs(n / 1.2e10 - 1) < 0.05)
    expect("bad inputs are refused", all(_raises(call) for call in (lambda: loq_fraction(1e-4, 10, 150, 0.5, 1000, 1.2), lambda: loq_fraction(1e-4, 10, 0.4, 0.5, 1000, 0.5), lambda: balance_uncertainty(1.0, 0.05), lambda: spikes_needed(0.1, 0), lambda: particles(1, -2, 19.3))))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
