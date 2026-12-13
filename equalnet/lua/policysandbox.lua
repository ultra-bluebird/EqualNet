-- Sandboxed, deterministic policy runner.
-- Written for Lua 5.4 (valid in 5.3). Not executed in the environment where it was written.
-- Run policies in a dedicated Lua state: the runner swaps the shared string metatable while a policy runs.
-- The policy runs in its own coroutine so the instruction hook never touches the caller's thread.

local M = {}

M.defaults = {
  maxinstructions = 200000,
  hookstep = 10,
  maxmemorykb = 4096,
  maxsourcebytes = 20000,
  maxdepth = 16,
  maxnodes = 2000,
  maxreasons = 20,
}

local decisions = { allow = true, hold = true, deny = true }

local function keyorder(a, b)
  local ta, tb = type(a), type(b)
  if ta ~= tb then return ta == "number" end
  return a < b
end

local function sortedkeys(t)
  assert(type(t) == "table", "sortedkeys needs a table")
  local keys = {}
  for key in pairs(t) do keys[#keys + 1] = key end
  table.sort(keys, keyorder)
  return keys
end

local function copyvalue(value, depth, budget, limits)
  budget.n = budget.n + 1
  if budget.n > limits.maxnodes then error("value is too large", 0) end
  local kind = type(value)
  if kind == "string" or kind == "boolean" then return value end
  if kind == "number" then
    if value ~= value or value == math.huge or value == -math.huge then error("non-finite number", 0) end
    return value
  end
  if kind ~= "table" then error("unsupported value type " .. kind, 0) end
  if depth >= limits.maxdepth then error("value is nested too deeply", 0) end
  local out = {}
  for key, item in pairs(value) do
    if type(key) ~= "string" and math.type(key) ~= "integer" then error("keys must be text or integers", 0) end
    out[key] = copyvalue(item, depth + 1, budget, limits)
  end
  return out
end

local function canonical(value)
  local kind = type(value)
  if kind == "string" then return string.format("%q", value) end
  if kind == "boolean" then return tostring(value) end
  if kind == "number" then
    if math.type(value) == "integer" then return string.format("%d", value) end
    return string.format("%.17gf", value)
  end
  local parts = {}
  for i, key in ipairs(sortedkeys(value)) do
    parts[i] = canonical(key) .. "=" .. canonical(value[key])
  end
  return "{" .. table.concat(parts, ",") .. "}"
end
M.canonical = canonical

local function safetostring(value)
  local kind = type(value)
  if kind == "string" or kind == "number" or kind == "boolean" or kind == "nil" then return tostring(value) end
  error("tostring is limited to text, numbers and booleans", 2)
end

local function buildenv()
  return {
    assert = assert, type = type, tonumber = tonumber, tostring = safetostring,
    ipairs = ipairs, select = select, sortedkeys = sortedkeys,
    string = { len = string.len, sub = string.sub, lower = string.lower, upper = string.upper },
    math = { floor = math.floor, ceil = math.ceil, abs = math.abs, max = math.max, min = math.min,
             huge = math.huge, tointeger = math.tointeger, type = math.type },
    table = { insert = table.insert, concat = table.concat },
  }
end

local function checkresult(result, limits)
  if type(result) ~= "table" then return nil, "policy must return a table" end
  local ok, plain = pcall(copyvalue, result, 0, { n = 0 }, limits)
  if not ok then return nil, "policy result is not plain data: " .. tostring(plain) end
  local count = 0
  for key in pairs(plain) do
    count = count + 1
    if key ~= "decision" and key ~= "reasons" then
      return nil, "policy result may only hold decision and reasons"
    end
  end
  if count ~= 2 then return nil, "policy result needs decision and reasons" end
  if not decisions[plain.decision] then return nil, "decision must be allow, hold or deny" end
  if type(plain.reasons) ~= "table" then return nil, "reasons must be a list" end
  local listed = 0
  for _ in pairs(plain.reasons) do listed = listed + 1 end
  if listed ~= #plain.reasons or listed > limits.maxreasons then
    return nil, "reasons must be a short plain list"
  end
  for _, reason in ipairs(plain.reasons) do
    if type(reason) ~= "string" then return nil, "each reason must be text" end
  end
  return plain, canonical(plain)
end

function M.run(source, input, overrides)
  local limits = {}
  for key, value in pairs(M.defaults) do limits[key] = value end
  for key, value in pairs(overrides or {}) do
    if limits[key] ~= nil and type(value) == "number" and value > 0 then limits[key] = value end
  end
  if type(source) ~= "string" then return nil, "policy source must be text" end
  if #source > limits.maxsourcebytes then return nil, "policy source is too large" end
  local copied, frozen = pcall(copyvalue, input, 0, { n = 0 }, limits)
  if not copied then return nil, "input is not plain data: " .. tostring(frozen) end
  local env = buildenv()
  local chunk, loaderror = load(source, "=policy", "t", env)
  if not chunk then return nil, "policy does not compile: " .. tostring(loaderror) end

  local meta = getmetatable("")
  local original = meta.__index
  collectgarbage("collect")
  local basekb = collectgarbage("count")
  local used = 0
  local worker = coroutine.create(function()
    local decide = chunk()
    if type(decide) ~= "function" then error("policy must return a function", 0) end
    return decide(frozen)
  end)
  debug.sethook(worker, function()
    used = used + limits.hookstep
    if used > limits.maxinstructions then error("instruction limit exceeded", 0) end
    if collectgarbage("count") - basekb > limits.maxmemorykb then error("memory limit exceeded", 0) end
  end, "", limits.hookstep)

  meta.__index = env.string
  local ok, outcome = coroutine.resume(worker)
  meta.__index = original

  if not ok then
    if type(outcome) ~= "string" then outcome = "policy raised a non-text error" end
    return nil, outcome
  end
  return checkresult(outcome, limits)
end

return M
