import { createHash } from "node:crypto";

const sha256 = (s) => createHash("sha256").update(s).digest("hex");

export class DeviceScopeRegistry {
  #entries = [];

  grant({ deviceLabel, purpose, scopes, expiresAt, grantedBy }) {
    if (!deviceLabel || !purpose || !Array.isArray(scopes) || scopes.length === 0) {
      throw new TypeError("deviceLabel, purpose and non-empty scopes are required");
    }
    if (grantedBy !== "stakeholder") throw new Error("only the stakeholder may grant device scope");
    return this.#append({ type: "GRANT", deviceLabel, purpose, scopes: [...scopes], expiresAt });
  }

  revoke(deviceLabel, purpose) {
    return this.#append({ type: "REVOKE", deviceLabel, purpose });
  }

  isPermitted(deviceLabel, purpose, scope, now = Date.now()) {
    let state = null;
    for (const e of this.#entries) {
      if (e.deviceLabel !== deviceLabel || e.purpose !== purpose) continue;
      state = e.type === "GRANT" ? e : null;
    }
    if (!state) return { decision: "UNRESOLVED", reason: "no_active_grant" };
    if (state.expiresAt !== undefined && now > state.expiresAt) {
      return { decision: "UNRESOLVED", reason: "grant_expired" };
    }
    return state.scopes.includes(scope)
      ? { decision: "PERMITTED", reason: "in_scope" }
      : { decision: "UNRESOLVED", reason: "out_of_scope" };
  }

  verifyChain() {
    let prev = "GENESIS";
    return this.#entries.every((e) => {
      const { hash, ...body } = e;
      const ok = e.prev === prev && hash === sha256(prev + JSON.stringify(body));
      prev = hash;
      return ok;
    });
  }

  export() {
    return structuredClone(this.#entries);
  }

  #append(body) {
    const prev = this.#entries.length ? this.#entries.at(-1).hash : "GENESIS";
    const entry = { seq: this.#entries.length + 1, ...body, prev };
    entry.hash = sha256(prev + JSON.stringify({ ...entry }));
    this.#entries.push(Object.freeze(entry));
    return entry.hash;
  }
}
