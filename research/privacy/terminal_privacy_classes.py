#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Host-local boundary at the terminal (object 31): privacy class of each interface item.
# [policy] raw neural and biophysical signals stay host-local. Only corrected intent (primitives-only) and telemetry frames
# (bounded telemetry) may cross, and only by the rules below. [design] Anything unresolved is host-local. Classification is a
# design proposal. It does not certify any device and never reads real signals.

from __future__ import annotations

from dataclasses import dataclass

HOST_LOCAL, PRIMITIVES_ONLY, BOUNDED_TELEMETRY, HOST_RELEASED = "HOST_LOCAL", "PRIMITIVES_ONLY", "BOUNDED_TELEMETRY", "HOST_RELEASED"
YES, NO, UNKNOWN = "YES", "NO", "UNKNOWN"
MAX_PRIMITIVE_ALPHABET = 256          # [assumption] design parameter, not a standard
DISCLOSURE = {HOST_LOCAL: 0, PRIMITIVES_ONLY: 1, BOUNDED_TELEMETRY: 2, HOST_RELEASED: 3}


@dataclass(frozen=True)
class Item:
    name: str
    derived_from_raw_signals: str
    invertible_to_raw: str
    identifies_host: str
    sensitive_inference: str       # infers health, mental state, or an operating condition of the host
    alphabet_size: int             # size of a closed value set, 0 if open-ended
    retention_s: int               # 0 means no retention
    scope_and_purpose_declared: str
    host_permission: str
    host_authorized_public: str
    restricted_secret: str = NO    # credentials, calibration, security, and consent-scope internals never cross


def classify(i: Item) -> tuple:
    flags = (i.derived_from_raw_signals, i.invertible_to_raw, i.identifies_host, i.sensitive_inference,
             i.scope_and_purpose_declared, i.host_permission, i.host_authorized_public, i.restricted_secret)
    if any(f not in (YES, NO) for f in flags):
        return HOST_LOCAL, "an unresolved flag is treated as host-local"
    if i.restricted_secret == YES:
        return HOST_LOCAL, "restricted secret never crosses, even with permission"
    if i.host_authorized_public == YES and i.host_permission == YES:
        return HOST_RELEASED, "host authorized public release"
    if i.invertible_to_raw == YES:
        return HOST_LOCAL, "can be inverted to raw signal"
    if (i.identifies_host == YES or i.sensitive_inference == YES) and i.host_permission != YES:
        return HOST_LOCAL, "identifying or sensitive without host permission"
    if 1 <= i.alphabet_size <= MAX_PRIMITIVE_ALPHABET and i.retention_s == 0 and i.identifies_host == NO:
        return PRIMITIVES_ONLY, "small closed alphabet, no retention, not identifying"
    if i.scope_and_purpose_declared == YES and i.host_permission == YES and i.retention_s > 0:
        return BOUNDED_TELEMETRY, "scope, purpose, permission and a finite retention are declared"
    return HOST_LOCAL, "no crossing rule is satisfied"


def _i(name, d, inv, ident, sens, alpha, ret, scope, perm, pub, secret=NO):
    return Item(name, d, inv, ident, sens, alpha, ret, scope, perm, pub, secret)


CATALOG = (
    (_i("raw_neural_samples", YES, YES, YES, YES, 0, 0, NO, NO, NO), HOST_LOCAL),
    (_i("spectral_feature_vector", YES, UNKNOWN, NO, YES, 0, 0, NO, NO, NO), HOST_LOCAL),
    (_i("corrected_intent_token", YES, NO, NO, NO, 64, 0, NO, NO, NO), PRIMITIVES_ONLY),
    (_i("confirm_or_cancel_flag", YES, NO, NO, NO, 2, 0, NO, NO, NO), PRIMITIVES_ONLY),
    (_i("link_latency_band", NO, NO, NO, NO, 8, 86400, YES, YES, NO), BOUNDED_TELEMETRY),
    (_i("battery_level_band", NO, NO, NO, NO, 10, 86400, YES, YES, NO), BOUNDED_TELEMETRY),
    (_i("error_counter", NO, NO, NO, NO, 0, 604800, YES, YES, NO), BOUNDED_TELEMETRY),
    (_i("fatigue_or_pacing_signal", YES, UNKNOWN, NO, YES, 0, 0, NO, NO, NO), HOST_LOCAL),
    (_i("psych_scalar_and_roh_inputs", YES, NO, NO, YES, 0, 0, NO, NO, NO), HOST_LOCAL),
    (_i("risk_label_without_permission", YES, NO, NO, YES, 3, 0, NO, NO, NO), HOST_LOCAL),
    (_i("risk_label_with_host_permission", YES, NO, NO, YES, 3, 0, NO, YES, NO), PRIMITIVES_ONLY),
    (_i("device_credentials", NO, NO, YES, YES, 0, 0, NO, NO, NO, YES), HOST_LOCAL),
    (_i("consent_scope_internals", NO, NO, YES, YES, 0, 0, NO, NO, NO, YES), HOST_LOCAL),
    (_i("host_published_status", NO, NO, NO, NO, 4, 0, YES, YES, YES), HOST_RELEASED),
    (_i("unlisted_new_item", UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN, 0, 0, UNKNOWN, UNKNOWN, UNKNOWN), HOST_LOCAL),
)


def run_checks() -> list:
    from dataclasses import replace
    out = [("every catalog item gets its expected class", all(classify(i)[0] == want for i, want in CATALOG))]
    out.append(("no raw or invertible item ever crosses", all(classify(replace(i, invertible_to_raw=YES))[0] in (HOST_LOCAL, HOST_RELEASED) for i, _ in CATALOG)))
    out.append(("withdrawing host permission never increases disclosure",
                all(DISCLOSURE[classify(replace(i, host_permission=NO))[0]] <= DISCLOSURE[classify(i)[0]] for i, _ in CATALOG)))
    out.append(("marking any flag unknown never increases disclosure",
                all(DISCLOSURE[classify(replace(i, identifies_host=UNKNOWN))[0]] <= DISCLOSURE[classify(i)[0]] for i, _ in CATALOG)))
    out.append(("an open-ended or oversized value set cannot be primitives-only",
                classify(replace(CATALOG[2][0], alphabet_size=0))[0] == HOST_LOCAL and classify(replace(CATALOG[2][0], alphabet_size=MAX_PRIMITIVE_ALPHABET + 1))[0] == HOST_LOCAL))
    creds = next(i for i, _ in CATALOG if i.name == "device_credentials")
    out.append(("a restricted secret stays host-local even with permission, scope, retention and release flags",
                classify(replace(creds, host_permission=YES, scope_and_purpose_declared=YES, retention_s=100, host_authorized_public=YES))[0] == HOST_LOCAL))
    out.append(("bounded telemetry needs a finite retention", classify(replace(CATALOG[4][0], retention_s=0))[0] != BOUNDED_TELEMETRY))
    return out


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    for i, _ in CATALOG:
        c, why = classify(i)
        print(f"  {i.name:34s} {c:18s} {why}")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
