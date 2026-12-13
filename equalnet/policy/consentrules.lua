-- Consent policy rules, written to be read by people.
-- The runner calls the function returned here with a plain input table:
--   consentstate     text, one of the consent states in the party schema
--   existence        text, the existence status of the party
--   requestedaction  text, the action being asked for
--   requestkind      text, the kind of request (for example "act" or "rank")
--   actionsallowed   list of text, the actions the party granted
-- It returns a decision (allow, hold or deny) and the reasons for it.
-- The strictest finding wins: deny over hold, hold over allow.

local severity = { allow = 1, hold = 2, deny = 3 }

local refused = { declined = true, withdrawn = true, paused = true }
local unasked = { notasked = true, requested = true, cannotbeasked = true, delegatedinput = true }

return function(input)
  local decision = "allow"
  local reasons = {}

  local function note(level, text)
    reasons[#reasons + 1] = text
    if severity[level] > severity[decision] then decision = level end
  end

  if input.requestkind == "rank" or input.requestkind == "score" or input.requestkind == "value" then
    note("deny", "Ranking, scoring or valuing a party is not permitted.")
  end

  if input.existence ~= "existing" then
    note("hold", "Existence is not established, so only needs and unknowns may be recorded.")
  end

  if refused[input.consentstate] then
    note("deny", "Participation is declined, withdrawn or paused. Standing and ordinary assistance are unchanged.")
  elseif unasked[input.consentstate] then
    note("hold", "No consent from the party is on record. A representative's input is not consent.")
  elseif input.consentstate == "granted" then
    local inscope = false
    for _, action in ipairs(input.actionsallowed or {}) do
      if action == input.requestedaction then inscope = true end
    end
    if not inscope then
      note("deny", "The requested action is outside the scope that was granted.")
    end
  else
    note("deny", "The consent state is not recognised.")
  end

  if decision == "allow" then
    reasons[#reasons + 1] = "Consent was granted for this action."
  end
  return { decision = decision, reasons = reasons }
end
