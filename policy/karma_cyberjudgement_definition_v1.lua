-- Advisory lint: refuses any use of Karma that would turn the definition into a mechanism.
local M = {}

local FORBIDDEN = {
  score=1, rank=1, gamify=1, gamble=1, balance=1, reward_scalar=1, eligibility=1,
  access_gate=1, consent_scope=1, moral_correction_prompt=1, penalty=1, tier_input=1,
  platform_inference=1, suspend_observation=1, control_of_judgement=1, authority_over_person=1,
}
local ALLOWED = { definition=1, companion_own_judgement=1, host_inspection=1 }

function M.check_use(use)
  if type(use) ~= "table" or type(use.kind) ~= "string" then return { ok=false, reason="malformed" } end
  if FORBIDDEN[use.kind] then return { ok=false, reason="forbidden_use:" .. use.kind } end
  if not ALLOWED[use.kind] then return { ok=false, reason="not_listed_default_deny" } end
  if (use.effect == "host_body" or use.effect == "host_device") and use.host_authorized ~= true then
    return { ok=false, reason="host_authority_required" }
  end
  if use.reads_inner_state == true then return { ok=false, reason="inner_state_forbidden" } end
  return { ok=true, reason="permitted_definition_use" }
end

return M
