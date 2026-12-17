export const ALWAYS_PERMITTED = Object.freeze(["stop", "pause", "isolate", "veto", "recover"]);
export const MAX_ACTION_CHARS = 100;

const deny = (reason) => Object.freeze({ decision: "DENY", reason });
const allow = (reason) => Object.freeze({ decision: "ALLOW_CLASSIFICATION_ONLY", reason });

export function decide(input, currentRevision) {
  const action = input?.action;
  if (typeof action !== "string" || [...action].length < 1 || [...action].length > MAX_ACTION_CHARS) {
    return deny("malformed_input");
  }
  if (ALWAYS_PERMITTED.includes(action)) return allow("always_permitted");
  if (input.policyRevision !== currentRevision) return deny("stale_policy");
  if (input.authorityVerified !== true) return deny("authority_unverified");
  if (input.consentState !== "GRANTED") return deny("consent_absent");
  const scope = input.consentScope;
  const inScope = Array.isArray(scope) &&
    scope.every((s) => typeof s === "string") &&
    scope.includes(action);
  if (!inScope) return deny("out_of_scope");
  const labelOk = input.provLabel === "CONFIRMED" || input.provLabel === "UNRESOLVED";
  const digestOk = typeof input.provDigest === "string" && input.provDigest.length > 0;
  if (!labelOk || !digestOk) return deny("provenance_missing");
  return allow("permitted_in_scope");
}
