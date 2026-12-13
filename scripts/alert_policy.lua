local M = {}

local function finite(v)
  return type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge
end

function M.decide(adv, ctx)
  if type(adv) ~= "table" or not finite(adv.score) or not finite(adv.t_s) then
    return { action = "ignore", reason = "invalid_advisory" }
  end
  if type(ctx) ~= "table" or type(ctx.consent) ~= "table" then
    return { action = "store_local", reason = "no_scope_declared" }
  end
  if ctx.consent.report ~= true then
    return { action = "store_local", reason = "reporting_not_permitted" }
  end
  if ctx.operator_approval ~= true then
    return { action = "queue_for_human_review", reason = "external_action_needs_approval" }
  end
  return {
    action = "release_minimal",
    fields = { "t_s", "coarse_cell", "commitment" },
    retention_days = ctx.retention_days or 0,
  }
end

return M
