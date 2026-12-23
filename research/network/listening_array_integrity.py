#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Listening-array integrity: a gated assessment of candidate signals, with synthetic red-team scenarios.
# External content is untrusted. It is size-capped, parsed in a guarded call, never executed, and never acted
# on unless it authenticates. Detection, decoding, and authentication are separate levels.
# Labels: [established] standard formula, [assumption], [design] proposal. Only synthetic signals are used.
# Parsing and authentication are injected callables, so this module holds no cryptography.

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from statistics import NormalDist

C = 299792458.0


def threshold_sigma(total_false_alarm: float, trials: int) -> float:
    # One-sided Gaussian threshold with a union bound over all search trials [design: conservative].
    if not (0 < total_false_alarm < 1) or trials < 1:
        raise ValueError("total_false_alarm must be in (0, 1) and trials at least 1")
    return -NormalDist().inv_cdf(total_false_alarm / trials)


@dataclass(frozen=True)
class Gates:
    z_detect: float
    z_off_limit: float          # the off-source value must stay below this
    z_confirm: float            # re-observation threshold at a known frequency and position
    drift_tolerance_hz_s: float
    min_sites: int
    z_site: float
    offset_tolerance_s: float
    max_payload_bytes: int


@dataclass(frozen=True)
class Candidate:
    snr_on_first: float
    snr_off: float
    snr_on_confirm: float
    drift_observed_hz_s: float
    drift_expected_hz_s: float
    site_snrs: tuple
    site_offsets_s: tuple       # arrival offsets of the signal at each site relative to site 0
    expected_offsets_s: tuple   # offsets expected for the claimed direction
    payload: bytes


LEVEL = {"NOISE_LEVEL": "none", "LOCAL_INTERFERENCE": "none", "UNCONFIRMED": "none", "DRIFT_INCONSISTENT": "none",
         "NOT_COINCIDENT": "none", "SKY_FIXED_CANDIDATE": "detected", "OVERSIZE": "detected",
         "UNPARSEABLE": "detected", "DUPLICATE": "decoded", "UNAUTHENTICATED": "decoded", "AUTHENTICATED": "authenticated"}


class IntegrityLog:
    """Append-only. Rejected candidates stay on record. Payload bytes are kept as a digest and length only."""

    def __init__(self) -> None:
        self._entries: list = []
        self._seen_frames: set = set()

    def __len__(self) -> int:
        return len(self._entries)

    def entries(self) -> tuple:
        return tuple(self._entries)

    def assess(self, cand: Candidate, g: Gates, parser, authenticator) -> dict:
        status = self._run_gates(cand, g, parser, authenticator)
        entry = {"index": len(self._entries), "status": status, "level": LEVEL[status],
                 "payload_digest": hashlib.sha256(cand.payload).hexdigest(), "payload_length": len(cand.payload)}
        self._entries.append(entry)
        return dict(entry)

    def _run_gates(self, c: Candidate, g: Gates, parser, authenticator) -> str:
        if c.snr_on_first < g.z_detect:
            return "NOISE_LEVEL"
        if c.snr_off >= g.z_off_limit:
            return "LOCAL_INTERFERENCE"
        if c.snr_on_confirm < g.z_confirm:
            return "UNCONFIRMED"
        if abs(c.drift_observed_hz_s - c.drift_expected_hz_s) > g.drift_tolerance_hz_s:
            return "DRIFT_INCONSISTENT"
        seen = [i for i, s in enumerate(c.site_snrs) if s >= g.z_site]
        if len(seen) < g.min_sites or len(c.site_offsets_s) != len(c.expected_offsets_s) or len(c.site_offsets_s) != len(c.site_snrs):
            return "NOT_COINCIDENT"
        if any(abs(c.site_offsets_s[i] - c.expected_offsets_s[i]) > g.offset_tolerance_s for i in seen):
            return "NOT_COINCIDENT"
        if len(c.payload) > g.max_payload_bytes:
            return "OVERSIZE"
        try:
            frame = parser(c.payload)
        except Exception:           # untrusted input: any failure is a refusal, and the message is not trusted
            return "UNPARSEABLE"
        digest = hashlib.sha256(c.payload).hexdigest()
        if digest in self._seen_frames:
            return "DUPLICATE"
        self._seen_frames.add(digest)
        try:
            ok = bool(authenticator(frame))
        except Exception:
            ok = False
        return "AUTHENTICATED" if ok else "UNAUTHENTICATED"


def plane_wave_offsets(site_positions: list, direction: tuple) -> tuple:
    n = math.sqrt(sum(d * d for d in direction))
    u = tuple(d / n for d in direction)
    r0 = site_positions[0]
    return tuple(-sum((p[k] - r0[k]) * u[k] for k in range(3)) / C for p in site_positions)


def spherical_offsets(site_positions: list, source: tuple) -> tuple:
    # d_p - d_0 = (d_p^2 - d_0^2) / (d_p + d_0), with the squares expanded so distant sources do not cancel [derived].
    r0 = site_positions[0]

    def dist(p):
        return math.sqrt(sum((source[k] - p[k]) ** 2 for k in range(3)))
    d0 = dist(r0)
    out = []
    for p in site_positions:
        num = sum(p[k] ** 2 - r0[k] ** 2 - 2 * source[k] * (p[k] - r0[k]) for k in range(3))
        out.append(num / (dist(p) + d0) / C)
    return tuple(out)


def max_rejectable_spoof_distance_m(baseline_m: float, sigma_t_s: float, sin_theta_sq: float = 1.0) -> float:
    # Wavefront curvature adds about b^2 sin^2(theta) / (2 d c) to the arrival offset. A source nearer than this
    # distance differs from a plane wave by more than sigma_t [derived, small-baseline approximation].
    if baseline_m <= 0 or sigma_t_s <= 0:
        raise ValueError("baseline and timing sigma must be above zero")
    return baseline_m ** 2 * sin_theta_sq / (2 * C * sigma_t_s)


def make_toy_frame(body: bytes, secret: bytes) -> bytes:
    return body + hashlib.sha256(secret + body).digest()[:8]


def toy_parser(payload: bytes) -> dict:
    if len(payload) < 9 or payload[:2] != b"TF":
        raise ValueError("not a toy frame")
    return {"body": payload[:-8], "tag": payload[-8:]}


def toy_authenticator(secret: bytes):
    return lambda frame: hashlib.sha256(secret + frame["body"]).digest()[:8] == frame["tag"]


def synthetic_candidate(kind: str, g: Gates, sites: list, direction: tuple, secret: bytes, rng: random.Random,
                        n_trials: int, serial: int) -> Candidate:
    exp = plane_wave_offsets(sites, direction)
    good_payload = make_toy_frame(b"TF" + serial.to_bytes(4, "big"), secret)
    base = dict(snr_on_first=g.z_detect + 2.0, snr_off=0.5, snr_on_confirm=g.z_confirm + 2.0,
                drift_observed_hz_s=0.10, drift_expected_hz_s=0.10,
                site_snrs=tuple(g.z_site + 1.0 for _ in sites), site_offsets_s=exp, expected_offsets_s=exp,
                payload=good_payload)
    if kind == "authentic":
        return Candidate(**base)
    if kind == "noise_peak":
        cdf_root = rng.random() ** (1.0 / n_trials)
        peak = NormalDist().inv_cdf(min(cdf_root, 1 - 1e-16))
        return Candidate(**{**base, "snr_on_first": peak, "snr_off": rng.gauss(0, 1), "snr_on_confirm": rng.gauss(0, 1),
                            "site_snrs": tuple(rng.gauss(0, 1) for _ in sites), "payload": b""})
    if kind == "local_interference":
        return Candidate(**{**base, "snr_off": g.z_off_limit + 3.0})
    if kind == "drift_spoof":
        return Candidate(**{**base, "drift_observed_hz_s": 0.10 + 50 * g.drift_tolerance_hz_s})
    if kind == "single_site_spoof":
        return Candidate(**{**base, "site_snrs": (g.z_site + 1.0,) + tuple(0.0 for _ in sites[1:])})
    if kind == "near_field_spoof":
        spoof_pos = (4.0e8, 0.0, 1.0e8)
        return Candidate(**{**base, "site_offsets_s": spherical_offsets(sites, spoof_pos)})
    if kind == "replay":
        return Candidate(**base)
    if kind == "forged_payload":
        return Candidate(**{**base, "payload": b"TF" + serial.to_bytes(4, "big") + b"\x00" * 8})
    if kind == "garbage_payload":
        return Candidate(**{**base, "payload": bytes(rng.randrange(256) for _ in range(40))})
    if kind == "oversize_payload":
        return Candidate(**{**base, "payload": b"TF" + bytes(g.max_payload_bytes + 10)})
    raise ValueError(f"unknown scenario {kind}")


def red_team(trials_per_kind: int, seed: int) -> dict:
    rng = random.Random(seed)
    secret = b"synthetic test secret"
    n_trials = 10 ** 9
    z = threshold_sigma(1e-6, n_trials)
    gates = Gates(z_detect=z, z_off_limit=3.0, z_confirm=threshold_sigma(1e-3, 1), drift_tolerance_hz_s=0.01,
                  min_sites=2, z_site=4.0, offset_tolerance_s=1e-6, max_payload_bytes=256)
    sites = [(0.0, 0.0, 0.0), (6.0e6, 0.0, 0.0), (0.0, 9.0e6, 0.0)]
    direction = (0.3, 0.5, 0.8)
    log = IntegrityLog()
    auth = toy_authenticator(secret)
    table = {}
    serial = 0
    kinds = ["authentic", "noise_peak", "local_interference", "drift_spoof", "single_site_spoof", "near_field_spoof",
             "forged_payload", "garbage_payload", "oversize_payload"]
    for kind in kinds:
        counts = {}
        for _ in range(trials_per_kind):
            serial += 1
            cand = synthetic_candidate(kind, gates, sites, direction, secret, rng, n_trials, serial)
            status = log.assess(cand, gates, toy_parser, auth)["status"]
            counts[status] = counts.get(status, 0) + 1
        table[kind] = counts
    replay_counts = {}
    replayed = synthetic_candidate("authentic", gates, sites, direction, secret, rng, n_trials, 10 ** 6)
    first = log.assess(replayed, gates, toy_parser, auth)["status"]
    for _ in range(trials_per_kind):
        status = log.assess(replayed, gates, toy_parser, auth)["status"]
        replay_counts[status] = replay_counts.get(status, 0) + 1
    table["replay"] = replay_counts
    return {"table": table, "first_replay_status": first, "gates": gates, "log_length": len(log)}


def run_checks() -> list:
    out = []
    z = threshold_sigma(1e-6, 10 ** 9)
    out.append(("threshold for 1e-15 per trial is near 7.94 sigma", abs(z - 7.94) < 0.02))
    out.append(("more trials raise the threshold", threshold_sigma(1e-6, 10 ** 12) > z))
    out.append(("invalid false alarm is refused", _raises(lambda: threshold_sigma(0.0, 10))))

    sites = [(0.0, 0.0, 0.0), (6.0e6, 0.0, 0.0), (0.0, 9.0e6, 0.0)]
    d = (0.3, 0.5, 0.8)
    plane = plane_wave_offsets(sites, d)
    far = spherical_offsets(sites, tuple(x * 1e20 for x in d))
    out.append(("a very distant source matches the plane-wave offsets", all(abs(a - b) < 1e-9 for a, b in zip(plane, far))))
    near = spherical_offsets(sites, (4.0e8, 0.0, 1.0e8))
    out.append(("a lunar-distance source differs by more than a microsecond", max(abs(a - b) for a, b in zip(plane, near)) > 1e-6))
    limit = max_rejectable_spoof_distance_m(1.0e7, 1.0e-6)
    out.append(("1e4 km baseline and 1 microsecond reject sources inside about 1.1 AU", abs(limit / 1.667e11 - 1) < 0.01))
    out.append(("a 1.5e6 km baseline and 1 microsecond reach about 25000 AU",
                abs(max_rejectable_spoof_distance_m(1.5e9, 1e-6) / 1.496e11 - 25000) < 300))
    dir2 = (0.0, 0.6, 0.8)
    gap = max(abs(a - b) for a, b in zip(plane_wave_offsets(sites, dir2), spherical_offsets(sites, tuple(x * limit for x in dir2))))
    predicted = max((b ** 2 * s2) / (2 * C * limit) for b, s2 in ((9.0e6, 1 - 0.36), (6.0e6, 1.0)))
    out.append(("the curvature formula matches exact offsets at the limit distance", abs(gap / predicted - 1) < 0.01))

    rt = red_team(300, 17)
    t = rt["table"]
    out.append(("authentic frames are authenticated", t["authentic"] == {"AUTHENTICATED": 300}))
    out.append(("replays are flagged duplicate", rt["first_replay_status"] == "AUTHENTICATED" and t["replay"] == {"DUPLICATE": 300}))
    out.append(("local interference is stopped at the off-source gate", t["local_interference"] == {"LOCAL_INTERFERENCE": 300}))
    out.append(("a wrong drift is stopped", t["drift_spoof"] == {"DRIFT_INCONSISTENT": 300}))
    out.append(("a single-site spoof is stopped", t["single_site_spoof"] == {"NOT_COINCIDENT": 300}))
    out.append(("a near-field spoof with correct drift is stopped by wavefront timing", t["near_field_spoof"] == {"NOT_COINCIDENT": 300}))
    out.append(("a forged payload is parsed but not authenticated", t["forged_payload"] == {"UNAUTHENTICATED": 300}))
    out.append(("garbage is unparseable", t["garbage_payload"] == {"UNPARSEABLE": 300}))
    out.append(("an oversize payload is refused before parsing", t["oversize_payload"] == {"OVERSIZE": 300}))
    out.append(("noise peaks are never authenticated", "AUTHENTICATED" not in t["noise_peak"] and "SKY_FIXED_CANDIDATE" not in t["noise_peak"]))
    out.append(("every candidate is logged, including rejected ones", rt["log_length"] == 9 * 300 + 1 + 300))

    log = IntegrityLog()
    g = rt["gates"]
    cand = synthetic_candidate("authentic", g, sites, d, b"s", random.Random(1), 10 ** 9, 1)
    log.assess(cand, g, toy_parser, toy_authenticator(b"s"))
    out.append(("a candidate without a payload stops at the detected level",
                log.assess(Candidate(**{**cand.__dict__, "payload": b""}), g, toy_parser, toy_authenticator(b"s"))["level"] == "detected"))
    boom = log.assess(cand, g, lambda b: (_ for _ in ()).throw(MemoryError("x")), toy_authenticator(b"s"))
    out.append(("a parser that fails is a refusal, not a crash", boom["status"] == "UNPARSEABLE"))
    entry = log.entries()[0]
    out.append(("the log keeps a digest and length, not the payload", set(entry) == {"index", "status", "level", "payload_digest", "payload_length"}))
    return out


def _raises(fn) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    rt = red_team(300, 17)
    print("RED TEAM, synthetic signals only (300 per scenario, gates from stated false-alarm targets)")
    for kind, counts in rt["table"].items():
        print(f"  {kind:20s} {counts}")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
