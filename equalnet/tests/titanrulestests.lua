-- Determinism and decision tests for the Titan advisory rules.
-- Run from the repository root: lua equalnet/tests/titanrulestests.lua
-- Written for Lua 5.4. Not executed in the environment where it was written.

local sandbox = dofile("equalnet/lua/policysandbox.lua")

local function readfile(path)
  local handle = assert(io.open(path, "rb"))
  local text = handle:read("a")
  handle:close()
  return text
end

local rules = readfile("equalnet/policy/titanrules.lua")
local failures = 0

local function report(name, ok, detail)
  if not ok then failures = failures + 1 end
  print((ok and "pass " or "FAIL ") .. name .. (detail and (" " .. tostring(detail)) or ""))
end

local function base(overrides)
  local input = {
    requestkind = "report", rangesok = "yes", idsmatch = "yes",
    hassko = "yes", hascode = "yes", vtrose = "no",
  }
  for key, value in pairs(overrides or {}) do input[key] = value end
  return input
end

local function decide(overrides)
  local result, text = sandbox.run(rules, base(overrides))
  return result and result.decision, result, text
end

local function mentions(result, phrase)
  if not result then return false end
  for _, reason in ipairs(result.reasons) do
    if reason:find(phrase, 1, true) then return true end
  end
  return false
end

report("a complete in-range report is allowed", decide() == "allow")
report("a reward request is denied", decide({ requestkind = "reward" }) == "deny")
report("a ranking request is denied", decide({ requestkind = "rank" }) == "deny")
report("an acceptance request is denied", decide({ requestkind = "accept" }) == "deny")
report("an action request is denied", decide({ requestkind = "act" }) == "deny")
report("an unknown request kind is denied", decide({ requestkind = "maybe" }) == "deny")
report("out-of-range input is denied", decide({ rangesok = "no" }) == "deny")
report("an unknown range flag is denied", decide({ rangesok = "maybe" }) == "deny")
report("mismatched shards are denied", decide({ idsmatch = "no" }) == "deny")
report("a missing supplier SKO is held", decide({ hassko = "no" }) == "hold")
report("missing code metadata is held", decide({ hascode = "no" }) == "hold")
report("both missing is held", decide({ hassko = "no", hascode = "no" }) == "hold")

local risen, risenresult = decide({ vtrose = "yes" })
report("a rising residual is still allowed", risen == "allow")
report("a rising residual is flagged for human review", mentions(risenresult, "rose"))

local heldrise, heldresult = decide({ hassko = "no", vtrose = "yes" })
report("a rising residual is flagged even when evidence is missing", heldrise == "hold" and mentions(heldresult, "rose"))

local _, flat = decide()
report("an allowed report says it is not a verdict, reward or ranking", mentions(flat, "not a verdict, a reward or a ranking"))

local _, denied = decide({ requestkind = "reward" })
report("a denial states that assistance is unchanged", mentions(denied, "ordinary assistance are unchanged"))
local _, held = decide({ hassko = "no" })
report("a hold states that assistance is unchanged", mentions(held, "ordinary assistance are unchanged"))

local missing = base()
missing.rangesok = nil
local result = sandbox.run(rules, missing)
report("a missing range flag is denied", result ~= nil and result.decision == "deny")

local first
local same = true
for _ = 1, 200 do
  local _, _, text = decide()
  first = first or text
  if text ~= first then same = false end
end
report("200 runs give identical canonical output", same)

local reordered = { vtrose = "no", hascode = "yes", hassko = "yes", idsmatch = "yes", rangesok = "yes", requestkind = "report" }
local _, text = sandbox.run(rules, reordered)
report("input key order does not change the output", text == first)

report("string methods work after the runs", ("abc"):rep(2) == "abcabc")
report("no hook is left on the main thread", debug.gethook() == nil)

os.exit(failures == 0 and 0 or 1)
