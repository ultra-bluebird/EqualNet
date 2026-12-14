-- SPDX-License-Identifier: MIT OR Apache-2.0
-- Karma vocabulary lint, Lua mirror of the Python reference. Proposed; not run
-- (Lua was not installed where this was written). All lists come from the generated export.
-- Input: one case per line, "kind<TAB>text". Output: "decision<TAB>reason" per line.
local V = dofile(arg[1])

local function has(list, x)
  for _, v in ipairs(list) do if v == x then return true end end
  return false
end

local function norm(s)
  s = (s:gsub("[ \t\n\r\f\v]+", " "))
  s = (s:gsub("^ ", ""))
  s = (s:gsub(" $", ""))
  return s
end

local function starts(s, p) return s:sub(1, #p) == p end
local function ends(s, p) return #p == 0 or s:sub(-#p) == p end

local function split(s)
  local out, i = {}, 1
  while true do
    local j = s:find(" ", i, true)
    if not j then out[#out + 1] = s:sub(i); break end
    out[#out + 1] = s:sub(i, j - 1)
    i = j + 1
  end
  return out
end

local function statement(n)
  local t = n:lower()
  if t:sub(-1) == "." then t = t:sub(1, -2) end
  for _, p in ipairs(V.forbidden_phrases) do
    if t:find(p, 1, true) then return "deny", "forbidden_phrase:" .. p end
  end
  for _, s in ipairs(V.subjects) do
    for _, v in ipairs(V.verbs) do
      for _, o in ipairs(V.objects) do
        local base = s .. " " .. v .. " " .. o
        if t == base or t == base .. " " .. V.scope then return "allow", "ok" end
      end
    end
  end
  local pre, suf = "the host may read ", " without control"
  if starts(t, pre) and ends(t, suf) and #t > #pre + #suf then
    local mid = t:sub(#pre + 1, #t - #suf)
    if mid:match("^[a-z0-9_]+$") then return "allow", "ok" end
  end
  return "deny", "not_in_grammar"
end

local function field(n)
  local spaces = { { V.namespace_deed, V.deed_types }, { V.namespace_risk, V.risk_types } }
  for _, pr in ipairs(spaces) do
    local ns, types = pr[1], pr[2]
    if starts(n, ns .. ".") then
      local ident, ty = n:sub(#ns + 2):match("^([a-z][a-z0-9_]*): ([a-z_]+)$")
      if not ident then return "deny", "malformed" end
      if ns == V.namespace_deed then
        for _, part in ipairs(V.forbidden_identifier_parts) do
          if ident:find(part, 1, true) then return "deny", "forbidden_identifier" end
        end
        if has(V.numeric_types, ty) then return "deny", "numeric_type_in_deed_namespace" end
      end
      if not has(types, ty) then return "deny", "type_not_allowed_for_namespace" end
      return "allow", "ok"
    end
  end
  return "deny", "malformed"
end

local function use(n)
  if not (starts(n, "use ") and ends(n, ";")) then return "deny", "malformed" end
  local body = n:sub(5, -2)
  local kind, rest = body, ""
  local i, j = body:find(" effect ", 1, true)
  if i then kind, rest = body:sub(1, i - 1), body:sub(j + 1) end
  local effect, needs = "none", false
  if rest ~= "" then
    local toks = split(rest)
    if #toks > 2 or not has(V.effects, toks[1]) or (#toks == 2 and toks[2] ~= "needs_host_authority") then
      return "deny", "malformed"
    end
    effect, needs = toks[1], #toks == 2
  elseif body:find(" effect", 1, true) then
    return "deny", "malformed"
  end
  if not kind:match("^[a-z_]+$") then return "deny", "malformed" end
  if has(V.forbidden_uses, kind) then return "deny", "forbidden_use:" .. kind end
  if not has(V.allowed_uses, kind) then return "deny", "use_not_listed" end
  if has(V.effects_needing_authority, effect) and not needs then return "deny", "host_authority_required" end
  return "allow", "ok"
end

for line in io.lines() do
  local kind, text = line:match("^([^\t]*)\t(.*)$")
  local d, r
  if not kind or text:find("[\128-\255]") then
    d, r = "deny", "malformed"
  else
    local n = norm(text)
    if n == "" or #n > V.max_length then d, r = "deny", "malformed"
    elseif kind == "statement" then d, r = statement(n)
    elseif kind == "field" then d, r = field(n)
    elseif kind == "use" then d, r = use(n)
    else d, r = "deny", "malformed" end
  end
  io.write(d, "\t", r, "\n")
end
