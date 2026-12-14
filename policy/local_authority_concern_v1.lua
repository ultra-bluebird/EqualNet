-- Records a concern as a hold flag only. cfg comes from the .aln artifact.
local M = {}

local FORBIDDEN = { inner_state=1, neural_data=1, telemetry=1, device_data=1,
                    identity_inference=1, stability_score=1, disclosure_refusal=1 }

function M.record(state, rec, cfg)
  if type(state) ~= "table" or type(rec) ~= "table" or type(cfg) ~= "table" then
    return state, { ok = false, reason = "malformed" }
  end
  if rec.recorder ~= "local_authority" then return state, { ok = false, reason = "recorder_not_local_authority" } end
  if rec.effect ~= "hold_further_integration_step" then return state, { ok = false, reason = "effect_not_hold" } end
  if type(cfg.categories) ~= "table" then return state, { ok = false, reason = "categories_unresolved_hold" } end
  if not cfg.categories[rec.category] then return state, { ok = false, reason = "category_not_approved" } end
  for k in pairs(rec) do
    if FORBIDDEN[k] then return state, { ok = false, reason = "forbidden_content:" .. k } end
  end
  local nxt = { tier = state.tier, level = state.level, open_concern = rec.concern_id }
  assert(nxt.tier == state.tier and nxt.level == state.level)   -- no reduction, ever
  return nxt, { ok = true, reason = "hold_recorded", notice = true, contest = true }
end

function M.close(state, ev, cfg)
  if type(cfg) ~= "table" or type(cfg.closers) ~= "table" then
    return state, { ok = false, reason = "closers_unresolved_hold" }
  end
  if not cfg.closers[ev and ev.closed_by] then return state, { ok = false, reason = "closer_not_permitted" } end
  return { tier = state.tier, level = state.level, open_concern = nil }, { ok = true, reason = "concern_closed" }
end

return M
