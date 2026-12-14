-- Advisory posture rules for descriptive research and code metrics.
-- Written for Lua 5.4 and for the policy sandbox in equalnet/lua/policysandbox.lua.
-- The input holds text flags only; the numbers are range-checked in Python before this runs.
-- decision allow: a descriptive report may be shown.
-- decision hold: some evidence is unresolved, so no complete report is given.
-- decision deny: the request is out of scope or a value is out of range.
-- Nothing here rewards, ranks, accepts or acts on anything.
return function(input)
  local reasons = {}

  if input.requestkind ~= "report" then
    reasons[#reasons + 1] = "Only a descriptive report is in scope. Rewards, ranking, acceptance and actions are not."
    reasons[#reasons + 1] = "Standing, protections and ordinary assistance are unchanged."
    return { decision = "deny", reasons = reasons }
  end

  if input.rangesok ~= "yes" then
    reasons[#reasons + 1] = "A value is missing, not a finite number, or outside its stated range, so no metrics are produced."
    reasons[#reasons + 1] = "Standing, protections and ordinary assistance are unchanged."
    return { decision = "deny", reasons = reasons }
  end

  if input.idsmatch ~= "yes" then
    reasons[#reasons + 1] = "The before and after rows describe different shards, so they are not compared."
    reasons[#reasons + 1] = "Standing, protections and ordinary assistance are unchanged."
    return { decision = "deny", reasons = reasons }
  end

  if input.hassko ~= "yes" or input.hascode ~= "yes" then
    reasons[#reasons + 1] = "Some evidence is missing and is reported as unresolved, not as a number."
    if input.vtrose == "yes" then
      reasons[#reasons + 1] = "The residual value rose between the two rows. Flagged for human review."
    end
    reasons[#reasons + 1] = "Standing, protections and ordinary assistance are unchanged."
    return { decision = "hold", reasons = reasons }
  end

  reasons[#reasons + 1] = "The metrics are descriptive and advisory. They are not a verdict, a reward or a ranking."
  if input.vtrose == "yes" then
    reasons[#reasons + 1] = "The residual value rose between the two rows. Flagged for human review."
  end
  return { decision = "allow", reasons = reasons }
end
