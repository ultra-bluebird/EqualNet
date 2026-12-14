"""Screening-only checks for site formulas: units, published tables, scaling, mass balance and the timing budget.

Release boundary. Every function here is a screening estimate for checking units and magnitudes. None is operational, none is used to
control a system, and field-emission derivations are excluded. A function refuses inputs outside the range it was checked for and raises
OutOfScreeningRange, so a result is never silently extrapolated.
Provenance. Each formula is labelled by what supports it here: supplied (stated in the brief), checked against published tables, checked
for dimensions, checked by scaling or checked by conservation. A formula that is only supplied is still only supplied.
Notes. The supplied settling form leaves out the fluid density. It is fine for aerosols in air, where the difference is about 0.1%, and wrong
by a factor of 1.6 for a mineral particle in water, so the function subtracts the fluid density and the table check shows the difference.
The Gaussian plume needs the spread values as inputs because no dispersion table was supplied. The wind floor of 1 m/s and the laminar
limit of 1 on the cubic law are assumed screening limits, not standards. The zero margin of the stage budget needs a qualified
electrical-safety reviewer. No margin is proposed here.
Direction. Higher settling or deposition velocity means faster removal from air. A larger timing margin is safer, and zero is no margin.

Usage:
  python sitescreening.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import math
import sys

import numpy as np

G = 9.80665
MEAN_FREE_PATH_AIR = 0.0665e-6
MEDIA = {"air": {"mu": 1.81e-5, "rho_f": 1.204, "slip": True}, "water": {"mu": 1.002e-3, "rho_f": 998.2, "slip": False}}
LENGTH, VOLUME, VELOCITY, FLOW, DENSITY, VISCOSITY, ACCEL, RESISTANCE = (1, 0, 0), (3, 0, 0), (1, 0, -1), (3, 0, -1), (-3, 1, 0), (-1, 1, -1), (1, 0, -2), (-1, 0, 1)


class OutOfScreeningRange(ValueError):
    pass


class Quantity:
    def __init__(self, value, dims):
        self.value, self.dims = float(value), tuple(dims)

    def _same(self, other):
        if not isinstance(other, Quantity) or other.dims != self.dims:
            raise ValueError("units do not match")

    def __add__(self, o):
        self._same(o)
        return Quantity(self.value + o.value, self.dims)

    def __sub__(self, o):
        self._same(o)
        return Quantity(self.value - o.value, self.dims)

    def __mul__(self, o):
        o = o if isinstance(o, Quantity) else Quantity(o, (0, 0, 0))
        return Quantity(self.value * o.value, tuple(a + b for a, b in zip(self.dims, o.dims)))

    def __truediv__(self, o):
        o = o if isinstance(o, Quantity) else Quantity(o, (0, 0, 0))
        return Quantity(self.value / o.value, tuple(a - b for a, b in zip(self.dims, o.dims)))

    def __pow__(self, n):
        return Quantity(self.value ** n, tuple(a * n for a in self.dims))


def positive(*xs):
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0 for x in xs):
        raise ValueError("a positive finite number is needed")


def cunningham(d_m: float, lam: float = MEAN_FREE_PATH_AIR) -> float:
    positive(d_m, lam)
    kn = 2 * lam / d_m
    return 1 + kn * (1.257 + 0.4 * math.exp(-1.1 / kn))


def stokes_settling(rho_p, d_m, medium="air", rho_f=None, mu=None, re_limit=0.1):
    positive(rho_p, d_m)
    m = MEDIA[medium]
    rho_f = m["rho_f"] if rho_f is None else rho_f
    mu = m["mu"] if mu is None else mu
    positive(mu)
    if rho_f < 0 or rho_p <= rho_f:
        raise OutOfScreeningRange("a particle no denser than the fluid does not settle")
    v = (rho_p - rho_f) * G * d_m ** 2 * (cunningham(d_m) if m["slip"] else 1.0) / (18 * mu)
    if max(rho_f, 1e-9) * v * d_m / mu > re_limit:
        raise OutOfScreeningRange("the particle Reynolds number is over the Stokes limit")
    return v


def deposition_velocity(v_g, r_a, r_b, r_s):
    if v_g < 0 or min(r_a, r_b, r_s) < 0 or not all(math.isfinite(x) for x in (v_g, r_a, r_b, r_s)) or r_a + r_b + r_s <= 0:
        raise ValueError("velocities and resistances must be finite and not negative, and the resistances not all zero")
    return v_g + 1.0 / (r_a + r_b + r_s)


def plume_concentration(q, u, h, x, y, z, sigma_y, sigma_z):
    positive(sigma_y, sigma_z)
    if q < 0 or h < 0 or z < 0 or x <= 0:
        raise ValueError("emission, height and receptor height must not be negative, and the receptor must be downwind")
    if u < 1.0:
        raise OutOfScreeningRange("below 1 m/s the plume screening form is not used")
    return q / (2 * math.pi * u * sigma_y * sigma_z) * math.exp(-y * y / (2 * sigma_y ** 2)) * (math.exp(-(z - h) ** 2 / (2 * sigma_z ** 2)) + math.exp(-(z + h) ** 2 / (2 * sigma_z ** 2)))


def cubic_law_flow(aperture, width, length, head_drop, rho=998.2, mu=1.002e-3, re_limit=1.0):
    positive(aperture, width, length, head_drop, rho, mu)
    q = rho * G * aperture ** 3 * width * head_drop / (12 * mu * length)
    if rho * (q / (aperture * width)) * aperture / mu > re_limit:
        raise OutOfScreeningRange("the flow is not laminar enough for the cubic law")
    return q


def recharge_capacity(rates):
    if len(rates) != 7 or not all(isinstance(r, Quantity) for r in rates):
        raise ValueError("seven rates are needed")
    for r in rates:
        rates[0]._same(r)
        if r.value < 0 or not math.isfinite(r.value):
            raise ValueError("rates must be finite and not negative")
    return min(rates, key=lambda r: r.value)


def net_water_service(d_i, d_theta, d_g, d_et, d_l):
    return d_i + d_theta + d_g - d_et - d_l


def stage_margin(stages_ms, limit_ms=500):
    if not stages_ms or any(s < 0 for s in stages_ms) or limit_ms <= 0:
        raise ValueError("stages must be non-negative and the limit positive")
    margin = limit_ms - sum(stages_ms)
    return {"total_ms": sum(stages_ms), "margin_ms": margin, "needs_review": margin <= 0}


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    print("formula | provenance here | check")
    for f, p, c in (("Stokes settling with slip correction", "supplied, then checked against published tables", "three sources below"), ("deposition velocity v_g + 1/(R_a + R_b + R_s)", "supplied, dimensions checked", "units and limits"),
                    ("Gaussian plume screening", "supplied, conservation checked", "mass balance"), ("cubic law", "supplied, scaling checked", "aperture cubed"), ("recharge capacity as the minimum of seven rates", "supplied, units checked", "bottleneck rule"),
                    ("net water service", "supplied, dimensions checked", "units"), ("stage budget", "supplied, arithmetic checked", "zero margin")):
        print(f"{f} | {p} | {c}")
    print("Stokes check | source | diameter um | published | computed | relative difference")
    rows = []
    for src, rho, tab, rho_f in (("UCSD aerosol notes, unit density, 20 C", 1000, {0.1: 9.0e-7, 1.0: 3.5e-5, 10.0: 3.0e-3}, 0.0), ("airknowledge, unit density, 25 C", 1000, {0.1: 8.7e-7, 1.0: 3.5e-5, 10.0: 3.04e-3}, 0.0), ("Polygee, oil 900 kg/m3, 20 C", 900, {1.0: 3.158e-5, 2.0: 1.173e-4, 10.0: 2.751e-3}, None)):
        for dum, pub in tab.items():
            v = stokes_settling(rho, dum * 1e-6, "air", rho_f=rho_f)
            rows.append((src, dum, pub, v, abs(v - pub) / pub))
            print(f"{src} | {dum} | {pub:.4g} | {v:.4g} | {rows[-1][4]:.1%}")
    expect("the settling velocity matches the unit-density tables within 5% (the 25 C table differs a little in temperature)", all(r[4] < 0.05 for r in rows[:6]), f"largest {max(r[4] for r in rows[:6]):.1%}")
    expect("the settling velocity matches the oil-droplet table within 1%", all(r[4] < 0.01 for r in rows[6:]), f"largest {max(r[4] for r in rows[6:]):.2%}")
    d, rho_p = Quantity(1e-5, LENGTH), Quantity(2650, DENSITY)
    expect("the dimensions of rho g d^2 / mu are those of a velocity", (rho_p * Quantity(G, ACCEL) * d ** 2 / Quantity(1.81e-5, VISCOSITY)).dims == VELOCITY)
    ratio = stokes_settling(2650, 1e-5, "water", rho_f=0.0) / stokes_settling(2650, 1e-5, "water")
    expect("leaving out the fluid density overstates settling in water by rho_p over rho_p minus rho_f, about 1.6 for a mineral particle", abs(ratio - 2650 / (2650 - 998.2)) < 1e-9, f"{ratio:.3f}")
    expect("the Stokes form refuses a particle too large for it and one lighter than its fluid", all(_raises(c, OutOfScreeningRange) for c in (lambda: stokes_settling(2650, 1e-4, "air"), lambda: stokes_settling(900, 1e-5, "water"))))
    vg = stokes_settling(1000, 1e-6)
    expect("deposition is at least the settling velocity and approaches it as the resistances grow", deposition_velocity(vg, 50, 100, 200) > vg and abs(deposition_velocity(vg, 1e9, 1e9, 1e9) - vg) < 1e-9 and (Quantity(1, RESISTANCE) ** -1).dims == VELOCITY)
    q, u, h, sy, sz = 1.0, 3.0, 10.0, 20.0, 10.0
    y, z = np.linspace(-8 * sy, 8 * sy, 801), np.linspace(0, h + 10 * sz, 801)
    grid = np.array([[plume_concentration(q, u, h, 500, yy, zz, sy, sz) for yy in y] for zz in z[::1]])
    total = np.trapz(np.trapz(grid, y, axis=1), z) * u
    expect("the plume conserves mass: the flux through a plane downwind equals the emission", abs(total - q) / q < 0.005, f"{total:.4f} for an emission of {q}")
    expect("at ground level on the centreline the plume reduces to its closed form, and calm wind and an upwind receptor are refused", abs(plume_concentration(q, u, h, 500, 0, 0, sy, sz) - q / (math.pi * u * sy * sz) * math.exp(-h * h / (2 * sz * sz))) < 1e-15 and _raises(lambda: plume_concentration(q, 0.5, h, 500, 0, 0, sy, sz), OutOfScreeningRange) and _raises(lambda: plume_concentration(q, u, h, -1, 0, 0, sy, sz), ValueError))
    base = cubic_law_flow(1e-4, 1.0, 1.0, 0.1)
    expect("the cubic law scales with the cube of the aperture and inversely with the length, and refuses turbulent flow", abs(cubic_law_flow(2e-4, 1.0, 1.0, 0.1) / base - 8) < 1e-9 and abs(cubic_law_flow(1e-4, 1.0, 2.0, 0.1) / base - 0.5) < 1e-9 and _raises(lambda: cubic_law_flow(2e-3, 1.0, 1.0, 5.0), OutOfScreeningRange))
    rates = [Quantity(v, VELOCITY) for v in (5, 3, 9, 4, 8, 7, 6)]
    expect("the recharge capacity is the smallest of the seven rates, and six rates or mixed units are refused", recharge_capacity(rates).value == 3 and _raises(lambda: recharge_capacity(rates[:6])) and _raises(lambda: recharge_capacity(rates[:6] + [Quantity(1, FLOW)])))
    v = [Quantity(x, VOLUME) for x in (10, 4, 3, 5, 2)]
    expect("net water service adds the gains and subtracts the losses, and refuses mixed units", net_water_service(*v).value == 10 + 4 + 3 - 5 - 2 and _raises(lambda: net_water_service(v[0], v[1], v[2], v[3], Quantity(2, FLOW))))
    stages = [50, 25, 75, 250, 100]
    budget = stage_margin(stages)
    expect("the stage budget adds to exactly 500 ms, so the margin is zero and the review flag is set", budget == {"total_ms": 500, "margin_ms": 0, "needs_review": True})
    expect("one millisecond less gives a margin of 1 ms and an overrun gives a negative margin", stage_margin([50, 25, 75, 250, 99])["margin_ms"] == 1 and stage_margin([50, 25, 75, 250, 101])["margin_ms"] == -1)
    expect("bad inputs are refused", all(_raises(c) for c in (lambda: stokes_settling(-1, 1e-6), lambda: cunningham(0), lambda: deposition_velocity(0.0, 0, 0, 0), lambda: stage_margin([]), lambda: cubic_law_flow(0, 1, 1, 1))))
    print("problems", results.count(False))
    return 1 if False in results else 0


def _raises(call, kind=ValueError) -> bool:
    try:
        call()
    except kind:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
