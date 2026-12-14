-- Forward-only integration step. All values arrive from the artifact and the companion; none are defined here.
local M = {}
local function nat(v) return type(v) == "number" and v == math.floor(v) and v >= 0 end

function M.step(s, r)
  if type(s) ~= "table" or type(r) ~= "table" or not nat(s.tier) or not nat(s.level) then
    return s, { ok = false, reason = "malformed_hold" }
  end
  if not (nat(r.host_cap) and nat(r.companion_cap)) then return s, { ok = false, reason = "caps_unresolved_hold" } end

  local ok = r.host_request == true and r.compliance_met == true
         and r.local_authority_observation_recorded == true
         and r.companion_decision == "admit" and r.companion_requirement_met == true
         and (s.level + 1) <= math.min(r.host_cap, r.companion_cap)

  if not ok then return s, { ok = true, reason = "hold", changed = false } end   -- never a reduction

  local nxt = { tier = s.tier, level = s.level + 1 }
  assert(nxt.level >= s.level and nxt.tier >= s.tier)
  return nxt, { ok = true, reason = "advanced", changed = true }
end

return M
