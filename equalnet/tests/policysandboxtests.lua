-- Determinism and sandbox tests for the policy runner.
-- Run from the repository root: lua equalnet/tests/policysandboxtests.lua
-- Written for Lua 5.4. Not executed in the environment where it was written.

local sandbox = dofile("equalnet/lua/policysandbox.lua")

local function readfile(path)
  local handle = assert(io.open(path, "rb"))
  local text = handle:read("a")
  handle:close()
  return text
end

local rules = readfile("equalnet/policy/consentrules.lua")
local failures = 0

local function report(name, ok, detail)
  if not ok then failures = failures + 1 end
  print((ok and "pass " or "FAIL ") .. name .. (detail and (" " .. tostring(detail)) or ""))
end

local function base(overrides)
  local input = {
    consentstate = "granted", existence = "existing", requestedaction = "answer",
    requestkind = "act", actionsallowed = { "answer", "summarise" },
  }
  for key, value in pairs(overrides or {}) do input[key] = value end
  return input
end

local function decide(overrides)
  local result, text = sandbox.run(rules, base(overrides))
  return result and result.decision, result, text
end

report("granted and in scope is allowed", decide() == "allow")
report("declined is denied", decide({ consentstate = "declined" }) == "deny")
report("withdrawn is denied", decide({ consentstate = "withdrawn" }) == "deny")
report("paused is denied", decide({ consentstate = "paused" }) == "deny")
report("cannot be asked is held", decide({ consentstate = "cannotbeasked" }) == "hold")
report("delegated input is held", decide({ consentstate = "delegatedinput" }) == "hold")
report("out of scope action is denied", decide({ requestedaction = "record" }) == "deny")
report("ranking request is denied", decide({ requestkind = "rank" }) == "deny")
report("unknown state is denied", decide({ consentstate = "maybe" }) == "deny")
report("future party is held", decide({ existence = "future" }) == "hold")

local _, refused = decide({ consentstate = "withdrawn" })
local statesassistance = false
for _, reason in ipairs(refused.reasons) do
  if reason:find("ordinary assistance are unchanged", 1, true) then statesassistance = true end
end
report("a refusal states that assistance is unchanged", statesassistance)

local first
local same = true
for _ = 1, 200 do
  local _, _, text = decide()
  first = first or text
  if text ~= first then same = false end
end
report("200 runs give identical canonical output", same)

local reordered = { actionsallowed = { "answer", "summarise" }, requestkind = "act", requestedaction = "answer",
                    existence = "existing", consentstate = "granted" }
local _, text = sandbox.run(rules, reordered)
report("input key order does not change the output", text == first)

local function refuses(name, source)
  local result, err = sandbox.run(source, base())
  report("refuses: " .. name, result == nil, err)
end

refuses("os access", "return function() return os.getenv('HOME') end")
refuses("io access", "return function() return io.open('x') end")
refuses("require", "return function() return require('os') end")
refuses("load", "return function() return load('return 1')() end")
refuses("dofile", "return function() return dofile('x') end")
refuses("debug access", "return function() return debug.getinfo(1) end")
refuses("metatable access", "return function() return getmetatable('').__index end")
refuses("pairs", "return function() for k in pairs({}) do end return {decision='allow', reasons={}} end")
refuses("pcall", "return function() return pcall(error) end")
refuses("string repeat", "return function() return ('x'):rep(1000000000) end")
refuses("pattern matching", "return function() return ('x'):find('.-.-.-y') end")
refuses("coroutines", "return function() return coroutine.create(print) end")
refuses("infinite loop", "return function() while true do end end")
refuses("memory growth", "return function() local s = 'x' for i = 1, 100 do s = s .. s end return {decision='allow', reasons={}} end")
refuses("deep recursion", "local function f(n) return 1 + f(n + 1) end return function() return f(1) end")
refuses("binary chunk", "\27Lua")
refuses("syntax error", "return function(")
refuses("not a function", "return 5")
refuses("table address as text", "return function() return tostring({}) end")
refuses("non-text error", "return function() assert(false, {}) end")
refuses("extra result field", "return function() return {decision='allow', reasons={}, score=1} end")
refuses("bad decision", "return function() return {decision='maybe', reasons={}} end")
refuses("reasons not a list", "return function() return {decision='allow', reasons='fine'} end")
refuses("result is a function", "return function() return function() end end")

local big = string.rep("-", 30000)
local result, err = sandbox.run(big, base())
report("refuses: oversized source", result == nil, err)

report("string methods work after hostile runs", ("abc"):rep(2) == "abcabc")
report("no hook is left on the main thread", debug.gethook() == nil)

os.exit(failures == 0 and 0 or 1)
