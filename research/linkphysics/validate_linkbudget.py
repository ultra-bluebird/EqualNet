#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Independent reference recomputation for the Lua link-budget calculator, plus a
# parser and comparer for its report text, and a policy-derived class-minimum check.
# Labels: [established] standard formula, [assumption], [design] proposal.

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys

C = 299792458.0
H = 6.62607015e-34
KB = 1.380649e-23
LY = 9.4607304725808e15
PROXIMA_M = 4.0e16

# Parameters duplicate the calculator's built-in cases so both sides use the same inputs.
CASES = [
    dict(name="Proxima radio narrowband", channel="RADIO", cls="BEACON", d=PROXIMA_M, lam=0.21,
         pt=1e7, gain=1e7, area=1e4, temp=20.0, bw=1.0, integ=1.0),
    dict(name="Proxima radio broadband", channel="RADIO", cls="STORE_FORWARD", d=PROXIMA_M, lam=0.21,
         pt=1e7, gain=1e7, area=1e4, temp=20.0, bw=1e6, integ=1.0),
    dict(name="Proxima optical", channel="OPTICAL", cls="STORE_FORWARD", d=PROXIMA_M, lam=1e-6,
         pt=1e6, aperture=10.0, eff=1.0, area=math.pi * 25, bpp=1.0, bg=0.0, integ=1.0),
    dict(name="1000 ly optical", channel="OPTICAL", cls="BEACON", d=1000 * LY, lam=1e-6,
         pt=1e6, aperture=10.0, eff=1.0, area=math.pi * 25, bpp=1.0, bg=0.0, integ=1.0),
    dict(name="Galactic centre optical", channel="OPTICAL", cls="BEACON", d=26000 * LY, lam=1e-6,
         pt=1e6, aperture=10.0, eff=1.0, area=math.pi * 25, bpp=1.0, bg=0.0, integ=1.0),
    dict(name="Realtime control at 100 ly", channel="RADIO", cls="REALTIME_CONTROL", d=100 * LY),
    dict(name="Galactic power grid", channel="RADIO", cls="POWER_GRID", d=100 * LY),
]

# The calculator's current placeholder class minimums (bit/s). They are not sourced values.
PLACEHOLDER_MINIMUMS = {"BEACON": 1e-6, "TIMING": 1e-6, "STORE_FORWARD": 1e-3,
                        "ARCHIVE": 1e-6, "LISTENING": 0.0}


def reference(case: dict) -> dict:
    cls = case["cls"]
    if cls == "POWER_GRID":
        return dict(eirp=0.0, flux=0.0, rx=0.0, noise=0.0, snr=0.0, photons=0.0, bps=0.0,
                    ebit=math.inf, verdict="NOT_APPLICABLE")
    if cls == "REALTIME_CONTROL":
        return dict(eirp=0.0, flux=0.0, rx=0.0, noise=0.0, snr=0.0, photons=0.0, bps=0.0,
                    ebit=math.inf, verdict="INFEASIBLE")
    d, lam = case["d"], case["lam"]
    if case["channel"] == "RADIO":
        eirp = case["pt"] * case["gain"]
        flux = eirp / (4 * math.pi * d * d)
        rx_flux = flux * case["area"]
        gr = 4 * math.pi * case["area"] / lam ** 2
        rx_friis = case["pt"] * case["gain"] * gr * (lam / (4 * math.pi * d)) ** 2
        if abs(rx_flux - rx_friis) > 1e-9 * rx_flux:
            raise AssertionError("flux and Friis routes disagree")
        noise = KB * case["temp"] * case["bw"]
        snr = rx_flux / noise
        bps = case["bw"] * math.log2(1 + snr)
        photons = 0.0
        rx = rx_flux
    else:
        gain = case["eff"] * (math.pi * case["aperture"] / lam) ** 2
        eirp = case["pt"] * gain
        flux = eirp / (4 * math.pi * d * d)
        rx = flux * case["area"]
        photons = rx / (H * C / lam)
        bps = photons * case["bpp"]
        noise = case["bg"]
        bg_rate = case["bg"] / (H * C / lam)
        snr = photons / bg_rate if bg_rate > 0 else math.inf
    ebit = case["pt"] / bps if bps > 0 else math.inf
    verdict = verdict_for(case, bps, snr)
    return dict(eirp=eirp, flux=flux, rx=rx, noise=noise, snr=snr, photons=photons,
                bps=bps, ebit=ebit, verdict=verdict)


def verdict_for(case: dict, bps: float, snr: float, minimums: dict | None = None) -> str:
    mins = PLACEHOLDER_MINIMUMS if minimums is None else minimums
    if bps * case["integ"] < 1:
        return "INFEASIBLE"
    if case["channel"] == "RADIO" and snr < 1:
        return "MARGINAL"
    if bps < mins.get(case["cls"], 1e-3):
        return "MARGINAL"
    return "FEASIBLE"


def required_rate_bps(message_bits: float, window_s: float) -> float:
    if not (math.isfinite(message_bits) and message_bits > 0):
        raise ValueError("message_bits must be finite and above zero")
    if not (math.isfinite(window_s) and window_s > 0):
        raise ValueError("window_s must be finite and above zero")
    return message_bits / window_s


def minimums_from_policy(policy: dict) -> dict:
    # Policy maps class name -> {"message_bits": number, "window_s": number}, supplied by the owner.
    out = {}
    for cls, spec in policy.items():
        if not isinstance(spec, dict) or set(spec) != {"message_bits", "window_s"}:
            raise ValueError(f"policy entry for {cls} needs exactly message_bits and window_s")
        out[cls] = required_rate_bps(float(spec["message_bits"]), float(spec["window_s"]))
    return out


NUM = r"([-+]?(?:\d+\.?\d*(?:[eE][-+]?\d+)?|inf|nan))"


def parse_report(text: str) -> list[dict]:
    blocks = [b for b in text.strip().split("\n\n") if b.strip()]
    parsed = []
    for b in blocks:
        row = {}
        m = re.search(r"^link: (.*) \[(\w+), (\w+)\]$", b, re.M)
        if not m:
            continue
        row["name"], row["channel"], row["cls"] = m.group(1), m.group(2), m.group(3)
        pats = {
            "eirp": rf"eirp: {NUM} W",
            "flux": rf"flux: {NUM} W/m2",
            "rx": rf"rx power: {NUM} W",
            "noise": rf"noise: {NUM} W",
            "snr": rf"^snr: {NUM}",
            "photons": rf"photons/s: {NUM}",
            "bps": rf"rate: {NUM} bit/s",
            "ebit": rf"energy/bit: {NUM} J",
        }
        for key, pat in pats.items():
            mm = re.search(pat, b, re.M)
            if mm:
                row[key] = float(mm.group(1))
        v = re.search(r"^verdict: (\w+)", b, re.M)
        if v:
            row["verdict"] = v.group(1)
        parsed.append(row)
    return parsed


def close(a: float, b: float, rtol: float) -> bool:
    if math.isinf(a) or math.isinf(b):
        return a == b
    if b == 0:
        return a == 0
    return abs(a - b) <= rtol * abs(b)


def compare(parsed: list[dict], rtol: float = 2e-3) -> list[str]:
    problems = []
    by_name = {p["name"]: p for p in parsed}
    for case in CASES:
        ref = reference(case)
        got = by_name.get(case["name"])
        if got is None:
            problems.append(f"missing case: {case['name']}")
            continue
        for key in ("eirp", "flux", "rx", "noise", "snr", "photons", "bps", "ebit"):
            if key not in got:
                problems.append(f"{case['name']}: field {key} missing")
            elif not close(got[key], ref[key], rtol):
                problems.append(f"{case['name']}: {key} got {got[key]:.4g} expected {ref[key]:.4g}")
        if got.get("verdict") != ref["verdict"]:
            problems.append(f"{case['name']}: verdict got {got.get('verdict')} expected {ref['verdict']}")
    return problems


def format_like_calculator(case: dict, ref: dict) -> str:
    # Reproduces the calculator's report layout to test the parser only. It is not calculator output.
    return "\n".join([
        f"link: {case['name']} [{case['channel']}, {case['cls']}]",
        f"tx power: {case.get('pt', 0):.4g} W  eirp: {ref['eirp']:.4g} W",
        f"flux: {ref['flux']:.4g} W/m2  rx power: {ref['rx']:.4g} W  noise: {ref['noise']:.4g} W",
        f"snr: {ref['snr']:.4g}  photons/s: {ref['photons']:.4g}",
        f"rate: {ref['bps']:.4g} bit/s  energy/bit: {ref['ebit']:.4g} J",
        f"verdict: {ref['verdict']} (note)",
    ])


def run_lua(script_path: str, interpreter: str = "lua") -> str:
    proc = subprocess.run([interpreter, script_path], capture_output=True, text=True, timeout=30, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"calculator exited with {proc.returncode}: {proc.stderr[:300]}")
    return proc.stdout


def self_checks() -> list[tuple[str, bool]]:
    out = []
    refs = {c["name"]: reference(c) for c in CASES}
    out.append(("narrowband rx power near 4.97e-17 W", close(refs["Proxima radio narrowband"]["rx"], 4.97e-17, 0.01)))
    out.append(("broadband snr near 0.18", close(refs["Proxima radio broadband"]["snr"], 0.18, 0.02)))
    out.append(("broadband rate near 2.39e5 bit/s", close(refs["Proxima radio broadband"]["bps"], 2.39e5, 0.01)))
    out.append(("optical Proxima photons above 1e7 per s", refs["Proxima optical"]["photons"] > 1e7))
    out.append(("1000 ly photons in the hundreds", 100 < refs["1000 ly optical"]["photons"] < 1000))
    out.append(("galactic centre photons below 1 per s", refs["Galactic centre optical"]["photons"] < 1))
    out.append(("galactic centre verdict INFEASIBLE", refs["Galactic centre optical"]["verdict"] == "INFEASIBLE"))
    out.append(("realtime control INFEASIBLE", refs["Realtime control at 100 ly"]["verdict"] == "INFEASIBLE"))
    out.append(("power grid NOT_APPLICABLE", refs["Galactic power grid"]["verdict"] == "NOT_APPLICABLE"))
    text = "\n\n".join(format_like_calculator(c, reference(c)) for c in CASES)
    out.append(("parser round trip finds no mismatches", compare(parse_report(text)) == []))
    tampered = text.replace("verdict: FEASIBLE", "verdict: MARGINAL", 1)
    out.append(("comparer detects a changed verdict", len(compare(parse_report(tampered))) >= 1))
    out.append(("policy rate is bits over window", close(required_rate_bps(1000.0, 100.0), 10.0, 1e-12)))
    rejected = False
    try:
        minimums_from_policy({"BEACON": {"message_bits": 8}})
    except ValueError:
        rejected = True
    out.append(("incomplete policy rejected", rejected))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate the link-budget calculator against independent references.")
    ap.add_argument("--calculator", help="path to the calculator script; its stdout is parsed")
    ap.add_argument("--interpreter", default="lua")
    ap.add_argument("--policy", help="JSON file: class -> {message_bits, window_s}, supplied by the owner")
    args = ap.parse_args()

    failures = [n for n, ok in self_checks() if not ok]
    print("reference cases (independent recomputation)")
    for c in CASES:
        r = reference(c)
        print(f"  {c['name']}: rx={r['rx']:.4g} W snr={r['snr']:.4g} photons/s={r['photons']:.4g} "
              f"rate={r['bps']:.4g} bit/s verdict={r['verdict']}")
    print("self checks:", "passed" if not failures else "failed: " + "; ".join(failures))

    status = 1 if failures else 0
    if args.calculator:
        problems = compare(parse_report(run_lua(args.calculator, args.interpreter)))
        print("calculator cross-check:", "no mismatches" if not problems else "")
        for p in problems:
            print("  mismatch:", p)
        status = status or (1 if problems else 0)
    else:
        print("calculator cross-check: not run (no --calculator given)")

    if args.policy:
        with open(args.policy, "r", encoding="utf-8") as fh:
            mins = minimums_from_policy(json.load(fh))
        print("policy-derived class minimums (bit/s):", {k: f"{v:.4g}" for k, v in mins.items()})
        for c in CASES:
            if c["cls"] in mins and c["cls"] not in ("POWER_GRID", "REALTIME_CONTROL"):
                r = reference(c)
                print(f"  {c['name']}: placeholder verdict {r['verdict']}, "
                      f"policy verdict {verdict_for(c, r['bps'], r['snr'], mins)}")
    else:
        print("class minimums: placeholder values only; supply --policy to derive them")
    return status


if __name__ == "__main__":
    sys.exit(main())
