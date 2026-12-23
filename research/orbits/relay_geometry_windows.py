#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Relay geometry windows: for each relay position and target direction, when are the target and the Earth link
# both usable? Circular, coplanar orbits are used. Labels: [established] constant or formula, [assumption],
# [derived] derived here. Target directions come from the caller. Constraint angles have no defaults.

from __future__ import annotations

import math
from dataclasses import dataclass

AU = 1.495978707e11            # m [established]
C = 299792458.0                # m/s [established]
GM_SUN = 1.32712440018e20      # m3/s2 [established]
YEAR_S = 365.25 * 86400.0      # Julian year, s [established]
MOON_DISTANCE = 3.844e8        # mean, m [assumption: circular, in the ecliptic]
MOON_PERIOD_S = 27.321661 * 86400.0
EARTH_RADIUS = 6.371e6
L2_DISTANCE = 1.5e9            # m from Earth along the Sun-Earth line [assumption: halo amplitude ignored]
OBLIQUITY = math.radians(23.43929111)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _norm(a)
    if n == 0:
        raise ValueError("zero vector")
    return (a[0] / n, a[1] / n, a[2] / n)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def angle_deg(a, b) -> float:
    c = max(-1.0, min(1.0, _dot(_unit(a), _unit(b))))
    return math.degrees(math.acos(c))


def equatorial_to_ecliptic_unit(ra_deg: float, dec_deg: float) -> tuple:
    ra, dec = math.radians(ra_deg), math.radians(dec_deg)
    x, y, z = math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec)
    return (x, y * math.cos(OBLIQUITY) + z * math.sin(OBLIQUITY), -y * math.sin(OBLIQUITY) + z * math.cos(OBLIQUITY))


@dataclass(frozen=True)
class Constraints:
    target_sun_exclusion_deg: float     # target must be at least this far from the Sun as seen from the relay
    link_sun_exclusion_deg: float       # Earth link must be at least this far from the Sun at both ends
    min_site_elevation_deg: float       # lunar site: target elevation above the local horizon
    min_link_elevation_deg: float       # lunar site: Earth elevation above the local horizon


@dataclass(frozen=True)
class Relay:
    name: str
    kind: str                           # "lunar_site", "l2", or "heliocentric"
    site_normal_body: tuple = (1.0, 0.0, 0.0)   # lunar site normal, body frame: +x toward Earth, +z ecliptic north
    radius_m: float = 0.0               # heliocentric orbit radius
    phase_rad: float = 0.0
    halo_amplitude_m: float = 0.0       # L2 only: circular offset about the Sun-Earth axis [assumption: not a true halo orbit]
    halo_period_s: float = 0.0


def heliocentric_period_s(radius_m: float) -> float:
    if not (math.isfinite(radius_m) and radius_m > 0):
        raise ValueError("radius_m must be above zero")
    return 2 * math.pi * math.sqrt(radius_m ** 3 / GM_SUN)


def _earth(t: float):
    w = 2 * math.pi * t / heliocentric_period_s(AU)
    return (AU * math.cos(w), AU * math.sin(w), 0.0)


def _relay_state(r: Relay, t: float):
    e = _earth(t)
    if r.kind == "l2":
        axis = _scale(e, 1 + L2_DISTANCE / AU)
        if r.halo_amplitude_m > 0:
            if r.halo_period_s <= 0:
                raise ValueError("halo_period_s must be above zero when an amplitude is given")
            ex = _unit(e)
            u2 = (-ex[1], ex[0], 0.0)
            psi = 2 * math.pi * t / r.halo_period_s + r.phase_rad
            axis = _add(axis, _add(_scale((0.0, 0.0, 1.0), r.halo_amplitude_m * math.cos(psi)),
                                   _scale(u2, r.halo_amplitude_m * math.sin(psi))))
        return axis, None
    if r.kind == "heliocentric":
        w = 2 * math.pi * t / heliocentric_period_s(r.radius_m) + r.phase_rad
        return (r.radius_m * math.cos(w), r.radius_m * math.sin(w), 0.0), None
    if r.kind == "lunar_site":
        phi = 2 * math.pi * t / MOON_PERIOD_S
        e_r = (math.cos(phi), math.sin(phi), 0.0)
        e_t = (-math.sin(phi), math.cos(phi), 0.0)
        pos = _add(e, _scale(e_r, MOON_DISTANCE))
        nx, ny, nz = r.site_normal_body
        normal = _add(_add(_scale(_scale(e_r, -1.0), nx), _scale(e_t, ny)), (0.0, 0.0, nz))
        return pos, _unit(normal)
    raise ValueError(f"unknown relay kind {r.kind}")


def usable_now(r: Relay, target: tuple, t: float, c: Constraints) -> dict:
    pos, normal = _relay_state(r, t)
    e = _earth(t)
    to_earth = _sub(e, pos)
    sun_dir = _scale(pos, -1.0)
    sun_ok = angle_deg(target, sun_dir) >= c.target_sun_exclusion_deg
    occult_ok = True
    if r.kind in ("lunar_site", "l2"):
        radius = math.degrees(math.asin(min(1.0, EARTH_RADIUS / _norm(to_earth))))
        occult_ok = angle_deg(target, to_earth) >= radius
    horizon_ok = True
    link_horizon_ok = True
    if normal is not None:
        horizon_ok = _dot(normal, target) >= math.sin(math.radians(c.min_site_elevation_deg))
        link_horizon_ok = _dot(normal, _unit(to_earth)) >= math.sin(math.radians(c.min_link_elevation_deg))
    link_sun_ok = (angle_deg(to_earth, sun_dir) >= c.link_sun_exclusion_deg and
                   angle_deg(_sub(pos, e), _scale(e, -1.0)) >= c.link_sun_exclusion_deg)
    link_ok = link_sun_ok and link_horizon_ok
    return {"usable": sun_ok and occult_ok and horizon_ok and link_ok, "target_ok": sun_ok and occult_ok and horizon_ok,
            "link_ok": link_ok, "light_time_s": _norm(to_earth) / C}


def window_stats(flags: list, step_s: float) -> dict:
    if not flags:
        raise ValueError("no samples")
    runs, gaps, cur, kind = [], [], 0, flags[0]
    for f in flags:
        if f == kind:
            cur += 1
        else:
            (runs if kind else gaps).append(cur)
            kind, cur = f, 1
    (runs if kind else gaps).append(cur)
    return {"usable_fraction": sum(flags) / len(flags), "windows": len(runs),
            "longest_window_s": max(runs, default=0) * step_s, "longest_gap_s": max(gaps, default=0) * step_s}


def simulate(relays: list, targets: dict, c: Constraints, duration_s: float, step_s: float) -> dict:
    if not (duration_s > 0 and step_s > 0 and step_s <= duration_s):
        raise ValueError("invalid duration or step")
    steps = int(duration_s / step_s)
    flags = {(r.name, n): [] for r in relays for n in targets}
    light = {r.name: 0.0 for r in relays}
    for i in range(steps):
        t = i * step_s
        for r in relays:
            first = True
            for n, tv in targets.items():
                s = usable_now(r, tv, t, c)
                flags[(r.name, n)].append(s["usable"])
                if first:
                    light[r.name] += s["light_time_s"]
                    first = False
    out = {}
    for key, f in flags.items():
        st = window_stats(f, step_s)
        st["mean_light_time_s"] = light[key[0]] / steps
        out[key] = st
    return out


def ground_visible_fraction(latitude_deg: float, declination_deg: float, min_elevation_deg: float) -> float:
    # Fraction of a sidereal day a fixed direction is above the elevation limit [derived from the horizon equation].
    phi, dec, el = (math.radians(v) for v in (latitude_deg, declination_deg, min_elevation_deg))
    denom = math.cos(phi) * math.cos(dec)
    if abs(denom) < 1e-12:
        return 1.0 if math.sin(phi) * math.sin(dec) >= math.sin(el) else 0.0
    cos_h0 = (math.sin(el) - math.sin(phi) * math.sin(dec)) / denom
    if cos_h0 >= 1:
        return 0.0
    if cos_h0 <= -1:
        return 1.0
    return math.acos(cos_h0) / math.pi


def run_checks() -> list:
    out = []
    ncp = equatorial_to_ecliptic_unit(0.0, 90.0)
    out.append(("celestial pole is 66.56 degrees above the ecliptic", abs(math.degrees(math.asin(ncp[2])) - 66.5607) < 1e-3))
    eq = equatorial_to_ecliptic_unit(0.0, 0.0)
    out.append(("RA 0, Dec 0 is ecliptic longitude 0, latitude 0", abs(eq[0] - 1) < 1e-12 and abs(eq[1]) < 1e-12 and abs(eq[2]) < 1e-12))
    out.append(("one astronomical unit orbit lasts a Julian year", abs(heliocentric_period_s(AU) / YEAR_S - 1) < 2e-4))
    out.append(("light time from L2 to Earth is about 5 s", abs(L2_DISTANCE / C - 5.0) < 0.01))

    beta, ex = 10.0, 20.0
    tgt = (math.cos(math.radians(beta)), 0.0, math.sin(math.radians(beta)))
    cons = Constraints(ex, 0.0, 0.0, 0.0)
    st = simulate([Relay("l2", "l2")], {"t": tgt}, cons, YEAR_S, 3600.0)[("l2", "t")]
    half = math.degrees(math.acos(math.cos(math.radians(ex)) / math.cos(math.radians(beta))))
    out.append(("L2 sun exclusion matches the analytic fraction", abs(st["usable_fraction"] - (1 - 2 * half / 360)) < 0.002))
    out.append(("one sun-exclusion gap per year at L2", st["windows"] <= 2 and st["longest_gap_s"] > 20 * 86400))
    far = simulate([Relay("far", "heliocentric", radius_m=2 * AU)], {"t": tgt}, Constraints(ex, 0.0, 0.0, 0.0),
                   heliocentric_period_s(2 * AU), 7200.0)[("far", "t")]
    out.append(("a far relay over its full orbit has the same exclusion fraction", abs(far["usable_fraction"] - (1 - 2 * half / 360)) < 0.003))
    linked = Constraints(ex, 5.0, 0.0, 0.0)
    axis = simulate([Relay("l2", "l2")], {"t": tgt}, linked, YEAR_S, 7200.0)[("l2", "t")]
    halo = simulate([Relay("l2h", "l2", halo_amplitude_m=3e8, halo_period_s=YEAR_S / 2)], {"t": tgt}, linked, YEAR_S, 7200.0)[("l2h", "t")]
    out.append(("an on-axis L2 relay fails the link exclusion because Earth and Sun line up", axis["usable_fraction"] == 0.0))
    out.append(("a halo-like offset restores the link", halo["usable_fraction"] > 0.5))

    plane = (1.0, 0.0, 0.0)
    near = simulate([Relay("near", "lunar_site", (1.0, 0.0, 0.0))], {"t": plane}, Constraints(0.0, 0.0, 0.0, 0.0), 13 * MOON_PERIOD_S, 3600.0)[("near", "t")]
    expected = 0.5 - 2 * math.degrees(math.asin(EARTH_RADIUS / MOON_DISTANCE)) / 360
    out.append(("near-side site sees an ecliptic target about half the time minus Earth occultation", abs(near["usable_fraction"] - expected) < 0.01))
    farside = simulate([Relay("far_side", "lunar_site", (-1.0, 0.0, 0.0))], {"t": plane}, Constraints(0.0, 0.0, 0.0, 0.0), 3 * MOON_PERIOD_S, 3600.0)[("far_side", "t")]
    out.append(("a far-side site has no direct Earth link", farside["usable_fraction"] == 0.0))
    pole = simulate([Relay("pole", "lunar_site", (0.0, 0.0, 1.0))], {"n": (0.0, 0.0, 1.0)}, Constraints(0.0, 0.0, 0.0, 5.0), 3 * MOON_PERIOD_S, 7200.0)[("pole", "n")]
    out.append(("a pole site with a 5 degree link limit has no Earth link when libration is ignored", pole["usable_fraction"] == 0.0))

    out.append(("window statistics count runs and gaps", window_stats([True, True, False, False, False, True], 10.0) ==
                {"usable_fraction": 0.5, "windows": 2, "longest_window_s": 20.0, "longest_gap_s": 30.0}))
    out.append(("all-usable samples have no gap", window_stats([True] * 5, 1.0)["longest_gap_s"] == 0.0))
    out.append(("ground fraction is a half at the equator on the celestial equator", abs(ground_visible_fraction(0.0, 0.0, 0.0) - 0.5) < 1e-12))
    out.append(("a circumpolar direction is always up", ground_visible_fraction(60.0, 80.0, 0.0) == 1.0))
    out.append(("a direction that never rises is never up", ground_visible_fraction(60.0, -50.0, 0.0) == 0.0))
    bad = False
    try:
        simulate([Relay("l2", "l2")], {"t": tgt}, cons, 10.0, 100.0)
    except ValueError:
        bad = True
    out.append(("a step longer than the duration is refused", bad))
    return out


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    targets = {"Proxima": equatorial_to_ecliptic_unit(217.39232147, -62.67607512),
               "Wolf359": equatorial_to_ecliptic_unit(164.10319031, 7.00272694)}
    cons = Constraints(target_sun_exclusion_deg=20.0, link_sun_exclusion_deg=5.0, min_site_elevation_deg=5.0, min_link_elevation_deg=5.0)
    relays = [Relay("lunar_near_side", "lunar_site", (1.0, 0.0, 0.0)), Relay("lunar_pole", "lunar_site", (0.0, 0.0, 1.0)),
              Relay("L2_on_axis", "l2"), Relay("L2_offset_3e5_km", "l2", halo_amplitude_m=3e8, halo_period_s=YEAR_S / 2),
              Relay("heliocentric_5AU", "heliocentric", radius_m=5 * AU)]
    res = simulate(relays, targets, cons, YEAR_S, 6 * 3600.0)
    print("ONE YEAR, 6 h steps; constraint angles are illustrative caller inputs")
    for (rn, tn), st in sorted(res.items()):
        print(f"  {rn:16s} {tn:8s} usable {st['usable_fraction']:.3f}, windows {st['windows']:4d}, "
              f"longest window {st['longest_window_s'] / 86400:6.1f} d, longest gap {st['longest_gap_s'] / 86400:6.1f} d, "
              f"mean light time to Earth {st['mean_light_time_s']:.4g} s")
    print(f"  ground terminal at latitude 33 N, elevation limit 20 deg, Proxima (Dec -62.7): {ground_visible_fraction(33.0, -62.67607512, 20.0):.3f} of a sidereal day")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
