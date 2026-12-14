-- SPDX-License-Identifier: MIT OR Apache-2.0
-- Forward-only integration step with the concern lifecycle. Proposed; not run
-- (Lua was not installed where this was written). Nothing here defines a threshold.
local M = {}

local PHASES = { none = true, window = true, elapsed = true }
local FORBIDDEN = { inner_state = 1, neural_data = 1, telemetry = 1, device_data = 1,
                    identity_inference = 1, stability_score = 1, disclosure_refusal = 1 }

local function nat(v) return type(v) == "number" and v == math.floor(v) and v >= 0 end
local function valid(s) return type(s) == "table" and nat(s.tier) and nat(s.level) and PHASES[s.concern] == true end
local function copy(s) return { tier = s.tier, level = s.level, concern = s.concern } end

function M.new(tier, level) return { tier = tier, level = level, concern = "none" } end

-- r: host_request, compliance_met, local_authority_observation_recorded, companion_admit,
--    requirement_met (booleans); host_cap, companion_cap (non-negative integers).
function M.advance(s, r)
  if not valid(s) or type(r) ~= "table" then return s, { ok = false, reason = "malformed_hold" } end
  if not (nat(r.host_cap) and nat(r.companion_cap)) then return s, { ok = false, reason = "caps_unresolved_hold" } end
  local ok = r.host_request == true and r.compliance_met == true
    and r.local_authority_observation_recorded == true
    and r.companion_admit == true and r.requirement_met == true
    and s.concern == "none"
    and (s.level + 1) <= math.min(r.host_cap, r.companion_cap)
  if not ok then return s, { ok = true, reason = "hold", changed = false } end   -- never a reduction
  local n = copy(s)
  n.level = s.level + 1
  assert(n.level >= s.level and n.tier == s.tier)
  return n, { ok = true, reason = "advanced", changed = true }
end

-- cfg.categories: map of approved concern categories (loaded from the artifact; unresolved means hold).
function M.record(s, rec, cfg)
  if not valid(s) or type(rec) ~= "table" or type(cfg) ~= "table" then return s, { ok = false, reason = "malformed" } end
  if rec.recorder ~= "local_authority" then return s, { ok = false, reason = "recorder_not_local_authority" } end
  if rec.effect ~= "hold_further_integration_step" then return s, { ok = false, reason = "effect_not_hold" } end
  if type(cfg.categories) ~= "table" then return s, { ok = false, reason = "categories_unresolved_hold" } end
  if not cfg.categories[rec.category] then return s, { ok = false, reason = "category_not_approved" } end
  for k in pairs(rec) do
    if FORBIDDEN[k] then return s, { ok = false, reason = "forbidden_content:" .. k } end
  end
  if s.concern ~= "none" then return s, { ok = false, reason = "concern_already_open" } end
  local n = copy(s)
  n.concern = "window"
  assert(n.tier == s.tier and n.level == s.level)
  return n, { ok = true, reason = "hold_recorded", notice = true, contest = true }
end

-- The caller confirms that the contest window has elapsed (value held in the artifact) before calling.
function M.tick(s)
  if not valid(s) or s.concern ~= "window" then return s, { ok = false, reason = "no_open_window" } end
  local n = copy(s)
  n.concern = "elapsed"
  return n, { ok = true, reason = "window_elapsed" }
end

-- cfg.closers: map of permitted coalitions ("comp", "la", "both"); unresolved means hold.
function M.close(s, ev, cfg)
  if not valid(s) or type(ev) ~= "table" or type(cfg) ~= "table" then return s, { ok = false, reason = "malformed" } end
  if type(cfg.closers) ~= "table" then return s, { ok = false, reason = "closers_unresolved_hold" } end
  if s.concern ~= "elapsed" then return s, { ok = false, reason = "window_not_elapsed" } end
  if not cfg.closers[ev.coalition] then return s, { ok = false, reason = "coalition_not_permitted" } end
  local n = copy(s)
  n.concern = "none"
  assert(n.tier == s.tier and n.level == s.level)
  return n, { ok = true, reason = "concern_closed" }
end

return M
