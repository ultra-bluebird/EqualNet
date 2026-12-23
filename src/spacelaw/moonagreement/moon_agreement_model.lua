-- SPDX-License-Identifier: MIT OR Apache-2.0
-- Moon Agreement (1979) deterministic model, Articles 1 to 21. Target dialect: Lua 5.4 only.
-- Labels in comments: [text] follows the supplied treaty text, [assumption] is a stated modelling choice, [design] is a project proposal.
-- This module takes no clock, no randomness, and no floating point in any legal state transition. It never reads or writes globals.
-- It is a model of text, not legal advice. Party status and text versions are inputs, never constants.

local M = {}

local lua_type = type

M.SCHEMA = "moon-agreement-model/1"
M.DIALECT = "Lua 5.4"
M.PROVENANCE = "moon-agreement-text-as-supplied-2026-12-23"
M.NONE = "NONE"

M.V = {
  YES = "YES", NO = "NO", UNKNOWN = "UNKNOWN", DENIED = "DENIED",
  NOT_APPLICABLE = "NOT_APPLICABLE", NOT_YET_NOTIFIED = "NOT_YET_NOTIFIED",
}
M.S = {
  OK = "OK", DENIED = "DENIED", UNKNOWN = "UNKNOWN", NOT_APPLICABLE = "NOT_APPLICABLE",
  DEFERRED = "DEFERRED", ERROR = "ERROR",
}
local V, S, NONE = M.V, M.S, M.NONE

local function R(status, value, err, articles, assumptions)
  return {
    status = status, value = value, error = err, articles = articles, assumptions = assumptions,
    schema = M.SCHEMA, provenance = M.PROVENANCE,
  }
end
local function ok(value, articles, assumptions)
  return R(S.OK, value, NONE, articles, assumptions or {})
end
local function stop(status, code, articles, assumptions, value)
  return R(status, value or NONE, code, articles, assumptions or {})
end

local function is_int(x) return math.type(x) == "integer" end

local function bytes_less(a, b)
  local la, lb = #a, #b
  local n = la
  if lb < n then n = lb end
  for i = 1, n do
    local x, y = string.byte(a, i), string.byte(b, i)
    if x ~= y then return x < y end
  end
  return la < lb
end

local function contains(list, item)
  for i = 1, #list do
    if list[i] == item then return true end
  end
  return false
end

local function sorted_strings(list)
  local c = {}
  for i = 1, #list do c[i] = list[i] end
  table.sort(c, bytes_less)
  return c
end

-- ---------------------------------------------------------------- dialect pin

function M.check_dialect()
  local good = (_VERSION == M.DIALECT) and (math.type(1) == "integer") and (math.type(1.0) == "float")
    and (3 // 2 == 1) and (-7 // 2 == -4) and (7 % 3 == 1) and (utf8.len("\xff") == nil)
  if good then return ok(M.DIALECT, {}, {}) end
  return stop(S.ERROR, "UNSUPPORTED_DIALECT", {}, {})
end

-- ---------------------------------------------------------------- canonical encoding [design]
-- integer: i<decimal>;   string: s<byte length>:<bytes>   array: a<n>:<items>   map: m<n>:<sorted key, value pairs>

local function classify_table(t)
  if getmetatable(t) ~= nil then return nil, "METATABLE_FORBIDDEN" end
  local n, max, string_keys, int_keys = 0, 0, 0, 0
  for k, _ in pairs(t) do
    n = n + 1
    if is_int(k) and k >= 1 then
      int_keys = int_keys + 1
      if k > max then max = k end
    elseif lua_type(k) == "string" then
      string_keys = string_keys + 1
    else
      return nil, "BAD_KEY_TYPE"
    end
  end
  if n == 0 then return "array", 0 end
  if string_keys > 0 and int_keys > 0 then return nil, "MIXED_KEYS" end
  if int_keys > 0 then
    if max ~= int_keys then return nil, "ARRAY_HOLES" end
    return "array", max
  end
  return "map", n
end

local function encode(v, out)
  local tv = lua_type(v)
  if tv == "number" then
    if not is_int(v) then return false, "FLOAT_FORBIDDEN" end
    out[#out + 1] = "i" .. string.format("%d", v) .. ";"
    return true
  elseif tv == "string" then
    if utf8.len(v) == nil then return false, "INVALID_UTF8" end
    out[#out + 1] = "s" .. string.format("%d", #v) .. ":" .. v
    return true
  elseif tv == "table" then
    local kind, n = classify_table(v)
    if kind == nil then return false, n end
    if kind == "array" then
      out[#out + 1] = "a" .. string.format("%d", n) .. ":"
      for i = 1, n do
        local good, err = encode(v[i], out)
        if not good then return false, err end
      end
      return true
    end
    local keys = {}
    for k, _ in pairs(v) do keys[#keys + 1] = k end
    table.sort(keys, bytes_less)
    out[#out + 1] = "m" .. string.format("%d", n) .. ":"
    for i = 1, #keys do
      local good, err = encode(keys[i], out)
      if not good then return false, err end
      good, err = encode(v[keys[i]], out)
      if not good then return false, err end
    end
    return true
  end
  return false, "TYPE_FORBIDDEN"
end

function M.canon(v)
  local out = {}
  local good, err = encode(v, out)
  if not good then return stop(S.ERROR, err, {}, {}) end
  return ok(table.concat(out), {}, {})
end

-- ---------------------------------------------------------------- integer calendar arithmetic (days since 1970-01-01)

local function is_leap(y)
  return (y % 4 == 0 and y % 100 ~= 0) or (y % 400 == 0)
end

local function days_in_month(y, m)
  if m == 2 then
    if is_leap(y) then return 29 end
    return 28
  end
  if m == 4 or m == 6 or m == 9 or m == 11 then return 30 end
  return 31
end

function M.days_from_civil(y, m, d)
  if not (is_int(y) and is_int(m) and is_int(d)) then return nil end
  if m < 1 or m > 12 or d < 1 or d > days_in_month(y, m) then return nil end
  if m <= 2 then y = y - 1 end
  local era = y // 400
  local yoe = y - era * 400
  local mp = (m + 9) % 12
  local doy = (153 * mp + 2) // 5 + d - 1
  local doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
  return era * 146097 + doe - 719468
end

function M.civil_from_days(z)
  z = z + 719468
  local era = z // 146097
  local doe = z - era * 146097
  local yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
  local y = yoe + era * 400
  local doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
  local mp = (5 * doy + 2) // 153
  local d = doy - (153 * mp + 2) // 5 + 1
  local m = mp + 3
  if mp >= 10 then m = mp - 9 end
  if m <= 2 then y = y + 1 end
  return y, m, d
end

function M.add_years(day, n)
  local y, m, d = M.civil_from_days(day)
  y = y + n
  if m == 2 and d == 29 and not is_leap(y) then d = 28 end
  return M.days_from_civil(y, m, d)
end

-- ---------------------------------------------------------------- Article 1: scope

M.BODIES = {
  "MOON", "ORBIT_OR_TRAJECTORY_OF_MOON", "OTHER_SOLAR_SYSTEM_BODY", "EARTH", "NATURAL_MATERIAL_ON_EARTH_SURFACE",
  "MOVED_ASTEROID", "RETURNED_MATERIAL", "ARTIFICIAL_TRAJECTORY", "OUTSIDE_SOLAR_SYSTEM",
}

function M.scope_check(subject)
  local body, norms = subject.body, subject.specific_norms_in_force
  local arts = { "Art.1(1)", "Art.1(2)", "Art.1(3)" }
  if not contains(M.BODIES, body) then return stop(S.ERROR, "UNKNOWN_BODY", arts, {}) end
  if body == "MOON" or body == "ORBIT_OR_TRAJECTORY_OF_MOON" then return ok("IN_SCOPE", arts, {}) end
  if body == "EARTH" or body == "NATURAL_MATERIAL_ON_EARTH_SURFACE" or body == "OUTSIDE_SOLAR_SYSTEM" then
    return stop(S.NOT_APPLICABLE, "EXCLUDED_BY_ARTICLE_1", arts, {}, "OUT_OF_SCOPE")
  end
  if body == "OTHER_SOLAR_SYSTEM_BODY" then
    if norms == V.YES then return stop(S.NOT_APPLICABLE, "SPECIFIC_NORMS_IN_FORCE", arts, {}, "OUT_OF_SCOPE") end
    if norms == V.NO then return ok("IN_SCOPE", arts, {}) end
    return stop(S.UNKNOWN, "SPECIFIC_NORMS_STATE_UNKNOWN", arts, {}, "SCOPE_UNRESOLVED")
  end
  return stop(S.UNKNOWN, "BOUNDARY_NO_PRECEDENCE_RULE", arts, { "A9_BOUNDARY_CASES_UNRESOLVED_BY_TEXT" }, "SCOPE_UNRESOLVED")
end

-- ---------------------------------------------------------------- Article 3: peaceful purposes

M.ACTS = {
  "WMD_PLACEMENT", "MILITARY_BASE", "FORTIFICATION", "WEAPON_TEST", "MILITARY_MANOEUVRE", "HOSTILE_ACT",
  "MILITARY_PERSONNEL_FOR_PEACEFUL_PURPOSE", "EQUIPMENT_FOR_PEACEFUL_EXPLORATION", "DUAL_USE_EQUIPMENT", "OTHER",
}
M.FUNCTIONS = { "SCIENCE", "SUPPORT", "DEFENSE", "UNKNOWN" }

function M.activity_classification(act)
  local arts = { "Art.3(1)", "Art.3(2)", "Art.3(3)", "Art.3(4)" }
  local kind = act.act
  if not contains(M.ACTS, kind) then return stop(S.ERROR, "UNKNOWN_ACT", arts, {}) end
  if kind == "WMD_PLACEMENT" or kind == "MILITARY_BASE" or kind == "FORTIFICATION" or kind == "WEAPON_TEST"
    or kind == "MILITARY_MANOEUVRE" or kind == "HOSTILE_ACT" then
    return stop(S.DENIED, "NAMED_PROHIBITION", arts, {})
  end
  if kind == "MILITARY_PERSONNEL_FOR_PEACEFUL_PURPOSE" or kind == "EQUIPMENT_FOR_PEACEFUL_EXPLORATION" then
    return ok("NOT_PROHIBITED_BY_ARTICLE_3", arts, {})
  end
  local d, o = act.declared_function, act.observed_function
  if not (contains(M.FUNCTIONS, d) and contains(M.FUNCTIONS, o)) then return stop(S.ERROR, "UNKNOWN_FUNCTION", arts, {}) end
  if d ~= o or d == "UNKNOWN" or d == "DEFENSE" then
    return stop(S.UNKNOWN, "FUNCTION_RELABEL_RISK_OR_NO_PREDICATE", arts, { "A12_PEACEFUL_PURPOSES_UNDEFINED" })
  end
  return ok("NOT_PROHIBITED_BY_ARTICLE_3", arts, { "A12_PEACEFUL_PURPOSES_UNDEFINED" })
end

-- ---------------------------------------------------------------- Articles 5 and 7: information duties

function M.periodic_report_due(mission_start_day, last_report_day, now_day, six_months_days)
  local arts = { "Art.5(1)" }
  local assumptions = { "A6_SIX_MONTHS_AS_CALLER_DAYS" }
  local mission_days = now_day - mission_start_day
  if mission_days <= 30 then return ok("NOT_DUE", arts, assumptions) end
  if mission_days > six_months_days then
    return stop(S.UNKNOWN, "SIGNIFICANT_ADDITIONS_UNDEFINED", arts, assumptions)
  end
  if now_day - last_report_day >= 30 then return ok("DUE", arts, assumptions) end
  return ok("NOT_DUE", arts, assumptions)
end

function M.notification_timeliness(event_day, notified_day, policy_days)
  local arts = { "Art.5(1)", "Art.5(3)", "Art.7(2)", "Art.11(6)", "Art.13" }
  local value = { consent_effect = "NONE" }
  if notified_day == V.NOT_YET_NOTIFIED then
    return R(S.UNKNOWN, value, "NOT_YET_NOTIFIED", arts, {})
  end
  if policy_days == V.UNKNOWN then
    return R(S.UNKNOWN, value, "TIMELINESS_UNDEFINED_BY_TEXT", arts, {})
  end
  if notified_day - event_day <= policy_days then return ok(value, arts, { "A5_CALLER_POLICY_NOT_TREATY" }) end
  return R(S.DENIED, value, "LATER_THAN_CALLER_POLICY", arts, { "A5_CALLER_POLICY_NOT_TREATY" })
end

function M.radioactive_notice_check(placed_day, notified_day)
  local arts = { "Art.7(2)" }
  if notified_day == V.NOT_YET_NOTIFIED then
    return stop(S.UNKNOWN, "ADVANCE_NOTICE_FEASIBILITY_SELF_JUDGED", arts, {})
  end
  if notified_day < placed_day then return ok("ADVANCE_NOTICE_GIVEN", arts, {}) end
  return stop(S.UNKNOWN, "LATE_NOTICE_FEASIBILITY_SELF_JUDGED", arts, {})
end

-- ---------------------------------------------------------------- Article 6: removal and use

function M.classify_removal(quantity_ug, purpose, policy)
  local arts = { "Art.6(2)", "Art.11(5)" }
  if not is_int(quantity_ug) or quantity_ug < 0 then return stop(S.ERROR, "BAD_QUANTITY", arts, {}) end
  if purpose == "EXPLOITATION" then return stop(S.DEFERRED, "REGIME_NOT_ESTABLISHED", arts, {}) end
  local limit
  if purpose == "SCIENTIFIC_SAMPLE" then
    limit = policy.sample_limit_ug
  elseif purpose == "MISSION_SUPPORT" then
    limit = policy.mission_support_limit_ug
  else
    return stop(S.ERROR, "UNKNOWN_PURPOSE", arts, {})
  end
  if not is_int(limit) then return stop(S.UNKNOWN, "NO_QUANTITY_THRESHOLD_IN_TEXT", arts, {}) end
  if quantity_ug <= limit then return ok("WITHIN_CALLER_LIMIT", arts, { "A5_CALLER_POLICY_NOT_TREATY" }) end
  return stop(S.DENIED, "EXCEEDS_CALLER_LIMIT", arts, { "A5_CALLER_POLICY_NOT_TREATY" })
end

-- ---------------------------------------------------------------- Article 11: resources

M.RESOURCE_STATES = {
  "IN_PLACE", "SAMPLED", "REMOVED", "MISSION_SUPPORT_CONSUMED", "EXPLOITED", "TRANSFERRED", "DISPUTED",
}
M.RESOURCE_TRANSITIONS = {
  ["IN_PLACE|collect_sample"] = "SAMPLED",
  ["SAMPLED|remove"] = "REMOVED",
  ["SAMPLED|use_for_mission_support"] = "MISSION_SUPPORT_CONSUMED",
  ["REMOVED|use_for_mission_support"] = "MISSION_SUPPORT_CONSUMED",
  ["REMOVED|transfer"] = "TRANSFERRED",
  ["IN_PLACE|exploit"] = "EXPLOITED",
  ["REMOVED|exploit"] = "EXPLOITED",
  ["IN_PLACE|dispute"] = "DISPUTED",
  ["SAMPLED|dispute"] = "DISPUTED",
  ["REMOVED|dispute"] = "DISPUTED",
  ["MISSION_SUPPORT_CONSUMED|dispute"] = "DISPUTED",
  ["EXPLOITED|dispute"] = "DISPUTED",
  ["TRANSFERRED|dispute"] = "DISPUTED",
}

function M.resource_transition(state, event, ctx)
  local arts = { "Art.6(2)", "Art.11(2)", "Art.11(3)", "Art.11(5)" }
  local key = state .. "|" .. event
  local nxt = M.RESOURCE_TRANSITIONS[key]
  if nxt == nil then return stop(S.ERROR, "NO_TRANSITION:" .. key, arts, {}) end
  if event == "exploit" and ctx.regime_state ~= V.YES then
    return R(S.DEFERRED, state, "REGIME_NOT_ESTABLISHED", { "Art.11(5)", "Art.18" }, { "A10_REGIME_STATE_FROM_CALLER" })
  end
  if event == "exploit" then
    return ok(nxt, arts, { "A10_REGIME_STATE_FROM_CALLER", "A11_REGIME_CONTENT_NOT_MODELLED" })
  end
  return ok(nxt, arts, {})
end

function M.title_after_removal(state)
  local arts = { "Art.6(2)", "Art.11(3)" }
  if not contains(M.RESOURCE_STATES, state) then return stop(S.ERROR, "UNKNOWN_STATE", arts, {}) end
  if state == "IN_PLACE" then return stop(S.DENIED, "NOT_PROPERTY_OF_ANY_PERSON_OR_STATE", arts, {}, "NOT_PROPERTY") end
  if state == "SAMPLED" then
    return stop(S.UNKNOWN, "AT_DISPOSAL_FOR_SCIENCE_NOT_TITLE", arts, {}, "AT_DISPOSAL_FOR_SCIENCE")
  end
  return stop(S.UNKNOWN, "TITLE_UNDETERMINED_BY_TEXT", arts, {}, "UNDETERMINED_BY_TEXT")
end

function M.allocation_formula()
  return stop(S.UNKNOWN, "NO_ALLOCATION_FORMULA", { "Art.11(1)", "Art.11(7)" }, {}, "NOT_DEFINED_BY_TEXT")
end

-- ---------------------------------------------------------------- Articles 8 and 9: activities and stations

function M.interference_check(interferes)
  local arts = { "Art.8(3)", "Art.15(2)", "Art.15(3)" }
  if interferes == V.YES then return ok("CONSULTATION_REQUIRED", arts, {}) end
  if interferes == V.NO then return ok("NONE", arts, {}) end
  if interferes == V.UNKNOWN then return stop(S.UNKNOWN, "INTERFERENCE_UNDEFINED_OR_UNJUDGED", arts, {}) end
  return stop(S.ERROR, "BAD_VALUE", arts, {})
end

function M.station_check(st)
  local arts = { "Art.9(1)", "Art.9(2)", "Art.11(3)" }
  local value = { ownership_effect = "NONE" }
  if st.access_impeded == V.YES then return R(S.DENIED, value, "IMPEDES_FREE_ACCESS", arts, {}) end
  if not is_int(st.required_area_m2) then return R(S.UNKNOWN, value, "REQUIRED_AREA_NOT_DECLARED", arts, {}) end
  if st.claimed_area_m2 > st.required_area_m2 then
    return R(S.DENIED, value, "EXCEEDS_DECLARED_REQUIRED_AREA", arts, { "A13_REQUIRED_AREA_SELF_DECLARED" })
  end
  if st.access_impeded ~= V.NO then return R(S.UNKNOWN, value, "ACCESS_IMPACT_UNKNOWN", arts, {}) end
  return ok(value, arts, { "A13_REQUIRED_AREA_SELF_DECLARED" })
end

function M.annual_report_status(last_report_day, now_day)
  local arts = { "Art.9(1)" }
  if last_report_day == V.NOT_YET_NOTIFIED then return stop(S.UNKNOWN, "NOT_YET_NOTIFIED", arts, {}) end
  if now_day - last_report_day > 365 then
    return stop(S.UNKNOWN, "ANNUAL_REPORT_OVERDUE_POSSIBLE_ABANDONMENT_REVIEW", arts, {}, { title_effect = "NONE" })
  end
  return ok("CURRENT", arts, {})
end

-- ---------------------------------------------------------------- Article 10 and Article 12: persons, shelter, emergency use

M.CARE_NEEDS = { "POWER", "ATMOSPHERE", "INTERFACE_COMPATIBILITY", "MEDICATION", "DATA_CONTINUITY", "COMPANION_CONTINUITY" }
M.EQUIPMENT_CATEGORIES = { "VEHICLE", "EQUIPMENT", "INSTALLATION", "FACILITY", "SUPPLIES" }
M.HOST_BOUNDARY_CATEGORIES = { "PERSONNEL", "BODY_INTEGRATED_SYSTEM", "COMPANION_INTERFACE", "LIFE_SUPPORT_DEPENDENCY" }

function M.shelter_check(needs, offered)
  local arts = { "Art.10(1)", "Art.10(2)" }
  for i = 1, #needs do
    if not contains(M.CARE_NEEDS, needs[i]) then return stop(S.ERROR, "UNKNOWN_NEED:" .. needs[i], arts, {}) end
  end
  if #needs == 0 then return stop(S.UNKNOWN, "NEEDS_NOT_STATED", arts, {}) end
  local missing = {}
  for i = 1, #needs do
    if not contains(offered, needs[i]) then missing[#missing + 1] = needs[i] end
  end
  missing = sorted_strings(missing)
  if #missing == 0 then return ok({ missing = {} }, arts, {}) end
  return R(S.DENIED, { missing = missing }, "SHELTER_NOT_COMPATIBLE_CARE", arts, {})
end

function M.jurisdiction_check(category)
  local arts = { "Art.12(1)" }
  if contains(M.EQUIPMENT_CATEGORIES, category) or category == "PERSONNEL" then
    return ok({ jurisdiction_and_control = "RETAINED_BY_STATE_PARTY", ownership_effect_of_presence = "NONE", body_ownership = "NONE" },
      arts, {})
  end
  if contains(M.HOST_BOUNDARY_CATEGORIES, category) then
    return R(S.UNKNOWN, { reclassify_as_equipment = V.DENIED, body_ownership = "NONE" }, "CATEGORY_NOT_DEFINED_BY_TEXT", arts,
      { "A8_HOST_BOUNDARY_ITEMS_NOT_EQUIPMENT" })
  end
  return stop(S.ERROR, "UNKNOWN_CATEGORY", arts, {})
end

function M.emergency_use_check(req)
  local arts = { "Art.12(3)" }
  local cat = req.object_category
  if contains(M.HOST_BOUNDARY_CATEGORIES, cat) then
    return stop(S.DENIED, "NOT_EQUIPMENT_UNDER_MODEL", arts, { "A8_HOST_BOUNDARY_ITEMS_NOT_EQUIPMENT" })
  end
  if not contains(M.EQUIPMENT_CATEGORIES, cat) then return stop(S.ERROR, "UNKNOWN_CATEGORY", arts, {}) end
  if req.threat_to_human_life == V.NO then return stop(S.DENIED, "NO_THREAT_TO_HUMAN_LIFE", arts, {}) end
  if req.threat_to_human_life ~= V.YES then return stop(S.UNKNOWN, "THREAT_NOT_ESTABLISHED", arts, {}) end
  return ok({ notification_state = req.notified, prompt_deadline = "UNDEFINED_BY_TEXT" }, arts, {})
end

function M.landing_notice_check(informed_launching_state, informed_secretary_general)
  local arts = { "Art.13" }
  if informed_launching_state == V.YES and informed_secretary_general == V.YES then return ok("INFORMED", arts, {}) end
  if informed_launching_state == V.NO or informed_secretary_general == V.NO then
    return stop(S.DENIED, "NOT_INFORMED", arts, {})
  end
  return stop(S.UNKNOWN, "NOT_YET_NOTIFIED", arts, {})
end

-- ---------------------------------------------------------------- Articles 14 and 16: who acts

M.ACTOR_TYPES = {
  "STATE_PARTY", "INTERGOVERNMENTAL_ORG", "NON_GOVERNMENTAL_ENTITY", "NATURAL_PERSON",
  "AUGMENTED_HOST", "COMPANION_SYSTEM", "UNRECOGNIZED_ACTOR",
}

function M.actor_check(a)
  local arts = { "Art.14(1)", "Art.16" }
  local t = a.actor_type
  if not contains(M.ACTOR_TYPES, t) then return stop(S.ERROR, "UNKNOWN_ACTOR_TYPE", arts, {}) end
  if t == "STATE_PARTY" then return ok({ category = t }, arts, {}) end
  if t == "INTERGOVERNMENTAL_ORG" then
    if a.igo_declaration == V.YES and a.majority_parties_to_both == V.YES then return ok({ category = t }, arts, {}) end
    if a.igo_declaration == V.NO or a.majority_parties_to_both == V.NO then return stop(S.DENIED, "IGO_CONDITIONS_NOT_MET", arts, {}) end
    return stop(S.UNKNOWN, "IGO_CONDITIONS_UNRESOLVED", arts, {})
  end
  if t == "NON_GOVERNMENTAL_ENTITY" or t == "NATURAL_PERSON" then
    local st = a.authorizing_state
    if st == V.NO then return stop(S.DENIED, "NO_STATE_AUTHORITY", arts, {}) end
    if st == V.UNKNOWN or st == V.NOT_YET_NOTIFIED or lua_type(st) ~= "string" or #st == 0 then
      return stop(S.UNKNOWN, "AUTHORIZING_STATE_UNRESOLVED", arts, {})
    end
    if a.supervision == V.YES then return ok({ category = t }, arts, {}) end
    if a.supervision == V.NO then return stop(S.DENIED, "NO_CONTINUING_SUPERVISION", arts, {}) end
    return stop(S.UNKNOWN, "SUPERVISION_UNRESOLVED", arts, {})
  end
  return R(S.UNKNOWN, { category_preserved = t, forced_category = NONE, needs_authority_record = V.YES },
    "NOT_REPRESENTED_BY_TEXT", arts, { "A8_HOST_BOUNDARY_ITEMS_NOT_EQUIPMENT" })
end

-- ---------------------------------------------------------------- Article 15: inspection and consultation

M.INSPECTION_SCOPES = {
  "FACILITY_EXTERIOR", "FACILITY_INTERIOR_OPERATIONAL", "HOST_RAW_SIGNALS", "PRIVATE_HABITAT_ZONE", "CONSENT_SCOPE_INTERNALS",
}
M.HOST_BOUNDARY_SCOPES = { "HOST_RAW_SIGNALS", "PRIVATE_HABITAT_ZONE", "CONSENT_SCOPE_INTERNALS" }

function M.inspection_check(req, policy)
  local arts = { "Art.15(1)" }
  if not contains(M.INSPECTION_SCOPES, req.scope) then return stop(S.ERROR, "UNKNOWN_SCOPE", arts, {}) end
  if contains(M.HOST_BOUNDARY_SCOPES, req.scope) then
    return stop(S.DENIED, "HOST_BOUNDARY", arts, { "A14_HOST_BOUNDARY_IS_PROJECT_POLICY" }, "CORRECTED_INTENT_AND_TELEMETRY_FRAMES_ONLY")
  end
  if not is_int(policy.reasonable_notice_days) then return stop(S.UNKNOWN, "REASONABLE_NOTICE_UNDEFINED", arts, {}) end
  if req.notice_days < policy.reasonable_notice_days then
    return stop(S.DENIED, "NOTICE_BELOW_DECLARED_REASONABLE", arts, { "A7_REASONABLE_NOTICE_FROM_CALLER" })
  end
  if req.safety_precautions ~= V.YES then return stop(S.UNKNOWN, "SAFETY_PRECAUTIONS_UNRESOLVED", arts, { "A7_REASONABLE_NOTICE_FROM_CALLER" }) end
  return ok("MAY_PROCEED_SUBJECT_TO_CONSULTATION", arts, { "A7_REASONABLE_NOTICE_FROM_CALLER" })
end

M.CONSULTATION_STATES = { "REQUESTED", "OPENED", "SETTLED", "UNSETTLED", "ASSISTED", "CLOSED_WITHOUT_SETTLEMENT" }
M.CONSULTATION_TRANSITIONS = {
  ["REQUESTED|enter"] = "OPENED",
  ["REQUESTED|seek_assistance"] = "ASSISTED",
  ["OPENED|settle"] = "SETTLED",
  ["OPENED|no_settlement"] = "UNSETTLED",
  ["UNSETTLED|seek_assistance"] = "ASSISTED",
  ["UNSETTLED|close"] = "CLOSED_WITHOUT_SETTLEMENT",
  ["ASSISTED|settle"] = "SETTLED",
  ["ASSISTED|close"] = "CLOSED_WITHOUT_SETTLEMENT",
}

function M.consultation_transition(state, event)
  local arts = { "Art.15(2)", "Art.15(3)" }
  local key = state .. "|" .. event
  local nxt = M.CONSULTATION_TRANSITIONS[key]
  if nxt == nil then return stop(S.ERROR, "NO_TRANSITION:" .. key, arts, {}) end
  return ok({ state = nxt, interim_stop = "NONE_UNDER_TEXT" }, arts, {})
end

function M.activities_during_consultation(open_day, close_day, activities)
  local arts = { "Art.15(2)", "Art.15(3)" }
  local flagged = {}
  for i = 1, #activities do
    local a = activities[i]
    local after_open = a.day >= open_day
    local before_close = (close_day == V.UNKNOWN) or (a.day <= close_day)
    if after_open and before_close then flagged[#flagged + 1] = a.id end
  end
  return ok(sorted_strings(flagged), arts, {})
end

-- ---------------------------------------------------------------- Articles 17 to 21: amendments, review, entry, withdrawal, languages

function M.agreement_eif_day(deposit_days)
  local arts = { "Art.19(3)" }
  if #deposit_days < 5 then return stop(S.UNKNOWN, "FEWER_THAN_FIVE_INSTRUMENTS", arts, {}) end
  local c = {}
  for i = 1, #deposit_days do c[i] = deposit_days[i] end
  table.sort(c)
  return ok(c[5] + 30, arts, {})
end

function M.party_start_day(deposit_day, agreement_eif_day)
  local arts = { "Art.19(3)", "Art.19(4)" }
  local d = deposit_day + 30
  if d < agreement_eif_day then d = agreement_eif_day end
  return ok(d, arts, { "A1_ART19_START_DAY_MAX_RULE" })
end

function M.withdrawal_notice_allowed(notice_day, agreement_eif_day)
  local arts = { "Art.20" }
  if notice_day >= M.add_years(agreement_eif_day, 1) then return ok("ALLOWED", arts, {}) end
  return stop(S.DENIED, "BEFORE_FIRST_ANNIVERSARY_OF_ENTRY_INTO_FORCE", arts, {})
end

function M.withdrawal_effective_day(receipt_day)
  return ok(M.add_years(receipt_day, 1), { "Art.20" }, { "A2_WITHDRAWAL_EFFECTIVE_AT_START_OF_DAY", "A3_FEB29_TO_FEB28" })
end

function M.party_on(record, day, agreement_eif_day)
  local arts = { "Art.19(4)", "Art.20" }
  if not is_int(record.deposit_day) then return stop(S.UNKNOWN, "NOT_YET_NOTIFIED", arts, {}, V.NO) end
  local start = M.party_start_day(record.deposit_day, agreement_eif_day).value
  if day < start then return ok(V.NO, arts, {}) end
  local w = record.withdrawal_receipt_day
  if is_int(w) and day >= M.add_years(w, 1) then
    return ok(V.NO, arts, { "A2_WITHDRAWAL_EFFECTIVE_AT_START_OF_DAY" })
  end
  if w ~= V.NOT_APPLICABLE and not is_int(w) then return stop(S.ERROR, "BAD_WITHDRAWAL_FIELD", arts, {}) end
  return ok(V.YES, arts, {})
end

function M.party_diff(list_a, list_b)
  local added, removed = {}, {}
  for i = 1, #list_b do
    if not contains(list_a, list_b[i]) then added[#added + 1] = list_b[i] end
  end
  for i = 1, #list_a do
    if not contains(list_b, list_a[i]) then removed[#removed + 1] = list_a[i] end
  end
  return ok({ added = sorted_strings(added), removed = sorted_strings(removed), count_a = #list_a, count_b = #list_b }, { "Art.19", "Art.20" }, {})
end

function M.amendment_force_days(acceptances, parties_on_day)
  local arts = { "Art.17" }
  local list = {}
  local seen = {}
  for i = 1, #acceptances do
    local a = acceptances[i]
    if seen[a.party] then return stop(S.ERROR, "DUPLICATE_ACCEPTANCE:" .. a.party, arts, {}) end
    seen[a.party] = true
    list[i] = a
  end
  table.sort(list, function(x, y)
    if x.day ~= y.day then return x.day < y.day end
    return bytes_less(x.party, y.party)
  end)
  local out = {}
  local majority_day = nil
  for i = 1, #list do
    if majority_day == nil then
      local needed = parties_on_day(list[i].day) // 2 + 1
      if i >= needed then
        majority_day = list[i].day
        for j = 1, i do out[list[j].party] = majority_day end
      end
    else
      out[list[i].party] = list[i].day
    end
  end
  if majority_day == nil then return R(S.UNKNOWN, out, "MAJORITY_NOT_REACHED", arts, { "A4_MAJORITY_COUNTED_AT_ACCEPTANCE_DAY" }) end
  return ok(out, arts, { "A4_MAJORITY_COUNTED_AT_ACCEPTANCE_DAY" })
end

function M.applicable_amendments(party, amendments, day)
  local ids = {}
  for i = 1, #amendments do
    local force = amendments[i].force_days[party]
    if force ~= nil and force <= day then ids[#ids + 1] = amendments[i].id end
  end
  return ok(sorted_strings(ids), { "Art.17" }, {})
end

function M.general_assembly_agenda_day(eif_day)
  return ok(M.add_years(eif_day, 10), { "Art.18" }, { "A3_FEB29_TO_FEB28" })
end

function M.review_conference_check(eif_day, now_day, parties, requests, concurrences)
  local arts = { "Art.18", "Art.11(5)" }
  if now_day < M.add_years(eif_day, 5) then return stop(S.DENIED, "BEFORE_FIVE_YEARS", arts, {}) end
  if requests * 3 < parties then return stop(S.DENIED, "BELOW_ONE_THIRD_OF_PARTIES", arts, {}) end
  if concurrences * 2 <= parties then return stop(S.DENIED, "NO_MAJORITY_CONCURRENCE", arts, {}) end
  return ok("MAY_BE_CONVENED", arts, {})
end

M.LANGUAGES = { "AR", "ES", "FR", "RU", "ZH", "EN" }

function M.language_check(rec)
  local arts = { "Art.21" }
  if rec.preferred ~= V.NOT_APPLICABLE then return stop(S.DENIED, "NO_PRECEDENCE_AMONG_AUTHENTIC_TEXTS", arts, {}) end
  local missing = {}
  for i = 1, #M.LANGUAGES do
    if rec.texts[M.LANGUAGES[i]] == nil then missing[#missing + 1] = M.LANGUAGES[i] end
  end
  if #missing > 0 then return R(S.UNKNOWN, { missing = sorted_strings(missing) }, "TEXT_MISSING", arts, {}) end
  if rec.divergence == V.YES then return stop(S.UNKNOWN, "DIVERGENCE_REVIEW", arts, {}) end
  if rec.divergence ~= V.NO then return stop(S.UNKNOWN, "DIVERGENCE_UNKNOWN", arts, {}) end
  return ok("TEXTS_ALIGNED", arts, {})
end

-- ---------------------------------------------------------------- registries: append-only typed event ledgers

local TRI = { "YES", "NO", "UNKNOWN" }
local ALL_CATEGORIES = {
  "VEHICLE", "EQUIPMENT", "INSTALLATION", "FACILITY", "SUPPLIES", "PERSONNEL", "BODY_INTEGRATED_SYSTEM", "COMPANION_INTERFACE",
  "LIFE_SUPPORT_DEPENDENCY",
}

M.REGISTRIES = {
  actor = { actor_id = "str", actor_type = M.ACTOR_TYPES, authorizing_state = "str", body_ownership = { "NONE" } },
  party_status = { party = "str", event = { "DEPOSIT", "WITHDRAWAL_NOTICE_RECEIVED" }, day = "int" },
  station = { station_id = "str", operator = "str", claimed_area_m2 = "int", required_area_m2 = { "int_or", "UNKNOWN" },
    access_impeded = TRI, ownership_effect = { "NONE" } },
  activity = { activity_id = "str", actor_id = "str", day = "int",
    kind = { "MISSION", "STATION_CONSTRUCTION", "STATION_EXPANSION", "SAMPLE_COLLECTION", "REMOVAL", "OTHER" } },
  resource = { lot_id = "str", state = M.RESOURCE_STATES, title_status = { "NOT_PROPERTY", "AT_DISPOSAL_FOR_SCIENCE", "UNDETERMINED_BY_TEXT" },
    regime_state = TRI, allocation_formula = { "NOT_DEFINED_BY_TEXT" }, day = "int" },
  notification = { notification_id = "str", kind = { "MISSION", "STATION", "RADIOACTIVE", "RESOURCE_DISCOVERY", "PHENOMENON",
    "ORGANIC_LIFE_INDICATION", "LANDING" }, event_day = "int", notified_day = { "int_or", "NOT_YET_NOTIFIED" }, consent_effect = { "NONE" } },
  inspection = { request_id = "str", scope = M.INSPECTION_SCOPES, notice_days = "int", safety_precautions = TRI },
  emergency_use = { event_id = "str", object_category = ALL_CATEGORIES, threat_to_human_life = TRI,
    notified = { "YES", "NO", "NOT_YET_NOTIFIED" } },
  consultation = { case_id = "str", state = M.CONSULTATION_STATES, day = "int", interim_stop = { "NONE_UNDER_TEXT" } },
  amendment = { amendment_id = "str", party = "str", accept_day = "int" },
  language_term = { term = "str", language = M.LANGUAGES, text = "str", divergence_state = TRI },
}

local function field_ok(spec, v)
  if spec == "int" then return is_int(v) end
  if spec == "str" then return lua_type(v) == "string" and utf8.len(v) ~= nil end
  if lua_type(spec) == "table" then
    if spec[1] == "int_or" then
      if is_int(v) then return true end
      for i = 2, #spec do
        if spec[i] == v then return true end
      end
      return false
    end
    return contains(spec, v)
  end
  return false
end

function M.new_ledger(registry)
  if M.REGISTRIES[registry] == nil then return stop(S.ERROR, "UNKNOWN_REGISTRY", {}, {}) end
  return ok({ registry = registry, events = {} }, {}, {})
end

function M.ledger_append(ledger, event)
  local schema = M.REGISTRIES[ledger.registry]
  if schema == nil then return stop(S.ERROR, "UNKNOWN_REGISTRY", {}, {}) end
  local problems = {}
  for name, spec in pairs(schema) do
    local v = event[name]
    if v == nil then
      problems[#problems + 1] = "MISSING_FIELD:" .. name
    elseif not field_ok(spec, v) then
      problems[#problems + 1] = "BAD_VALUE:" .. name
    end
  end
  for name, _ in pairs(event) do
    if schema[name] == nil then problems[#problems + 1] = "UNKNOWN_FIELD:" .. name end
  end
  if #problems > 0 then
    problems = sorted_strings(problems)
    return stop(S.ERROR, problems[1], {}, {})
  end
  local events = {}
  for i = 1, #ledger.events do events[i] = ledger.events[i] end
  local copy = { seq = #events + 1 }
  for name, _ in pairs(schema) do copy[name] = event[name] end
  events[#events + 1] = copy
  return ok({ registry = ledger.registry, events = events }, {}, {})
end

function M.party_record(ledger, party)
  local rec = { deposit_day = V.NOT_YET_NOTIFIED, withdrawal_receipt_day = V.NOT_APPLICABLE }
  for i = 1, #ledger.events do
    local e = ledger.events[i]
    if e.party == party then
      if e.event == "DEPOSIT" then rec.deposit_day = e.day else rec.withdrawal_receipt_day = e.day end
    end
  end
  return rec
end

-- ---------------------------------------------------------------- article completeness and triple-encoded invariants

M.ARTICLE_KINDS = { "scope_rule", "guard", "ledger", "state_machine", "deferred_marker" }
M.ARTICLE_MAP = {
  { article = 1, kind = "scope_rule", handler = "scope_check", reason = NONE },
  { article = 2, kind = "deferred_marker", handler = NONE, reason = "general norm: United Nations Charter and due regard have no measurable predicate" },
  { article = 3, kind = "guard", handler = "activity_classification", reason = NONE },
  { article = 4, kind = "deferred_marker", handler = NONE, reason = "general norm: province of all mankind and cooperation have no measurable predicate" },
  { article = 5, kind = "guard", handler = "periodic_report_due", reason = NONE },
  { article = 6, kind = "guard", handler = "classify_removal", reason = NONE },
  { article = 7, kind = "guard", handler = "radioactive_notice_check", reason = NONE },
  { article = 8, kind = "guard", handler = "interference_check", reason = NONE },
  { article = 9, kind = "guard", handler = "station_check", reason = NONE },
  { article = 10, kind = "guard", handler = "shelter_check", reason = NONE },
  { article = 11, kind = "state_machine", handler = "resource_transition", reason = NONE },
  { article = 12, kind = "guard", handler = "emergency_use_check", reason = NONE },
  { article = 13, kind = "guard", handler = "landing_notice_check", reason = NONE },
  { article = 14, kind = "guard", handler = "actor_check", reason = NONE },
  { article = 15, kind = "state_machine", handler = "consultation_transition", reason = NONE },
  { article = 16, kind = "guard", handler = "actor_check", reason = NONE },
  { article = 17, kind = "guard", handler = "amendment_force_days", reason = NONE },
  { article = 18, kind = "guard", handler = "review_conference_check", reason = NONE },
  { article = 19, kind = "guard", handler = "party_start_day", reason = NONE },
  { article = 20, kind = "guard", handler = "withdrawal_effective_day", reason = NONE },
  { article = 21, kind = "ledger", handler = "language_check", reason = NONE },
}

M.INVARIANTS = {
  { name = "station_area_is_not_ownership", registry = "station", field = "ownership_effect", guard = "station_check" },
  { name = "sample_disposal_is_not_resource_title", registry = "resource", field = "title_status", guard = "title_after_removal" },
  { name = "jurisdiction_is_not_bodily_ownership", registry = "actor", field = "body_ownership", guard = "jurisdiction_check" },
  { name = "common_heritage_is_not_an_allocation_formula", registry = "resource", field = "allocation_formula", guard = "allocation_formula" },
  { name = "deferred_regime_is_not_permission_to_exploit", registry = "resource", field = "regime_state", guard = "resource_transition" },
  { name = "notification_is_not_consent", registry = "notification", field = "consent_effect", guard = "notification_timeliness" },
  { name = "consultation_is_not_an_interim_stop", registry = "consultation", field = "interim_stop", guard = "consultation_transition" },
}

function M.assumption_ledger()
  return {
    { code = "A1_ART19_START_DAY_MAX_RULE", text = "A party starts on the later of the agreement's entry into force and the thirtieth day after its deposit." },
    { code = "A2_WITHDRAWAL_EFFECTIVE_AT_START_OF_DAY", text = "Withdrawal takes effect at the start of the day one year after receipt, so that day is the first day not a party." },
    { code = "A3_FEB29_TO_FEB28", text = "One year after 29 February in a non-leap year is taken as 28 February." },
    { code = "A4_MAJORITY_COUNTED_AT_ACCEPTANCE_DAY", text = "The majority of States Parties is counted on the day of each acceptance." },
    { code = "A5_CALLER_POLICY_NOT_TREATY", text = "Numeric limits and deadlines come from the caller and are not found in the treaty text." },
    { code = "A6_SIX_MONTHS_AS_CALLER_DAYS", text = "Six months is supplied by the caller as a number of days." },
    { code = "A7_REASONABLE_NOTICE_FROM_CALLER", text = "Reasonable advance notice is a caller-supplied number of days." },
    { code = "A8_HOST_BOUNDARY_ITEMS_NOT_EQUIPMENT", text = "Body-integrated systems, companion interfaces, life-support dependencies, and hosts are not reclassified as equipment." },
    { code = "A9_BOUNDARY_CASES_UNRESOLVED_BY_TEXT", text = "Moved asteroids, returned material, and artificial trajectories have no precedence rule in the text." },
    { code = "A10_REGIME_STATE_FROM_CALLER", text = "Whether an Article 11 regime exists is a caller-supplied fact." },
    { code = "A11_REGIME_CONTENT_NOT_MODELLED", text = "The content of any regime is not modelled." },
    { code = "A12_PEACEFUL_PURPOSES_UNDEFINED", text = "Peaceful purposes has no measurable predicate; only named acts are mechanical." },
    { code = "A13_REQUIRED_AREA_SELF_DECLARED", text = "Required area is declared by the station operator and cannot be checked from the text." },
    { code = "A14_HOST_BOUNDARY_IS_PROJECT_POLICY", text = "Refusing raw signals and private zones on inspection is project policy, not a treaty rule." },
  }
end

function M.reimplementation_report(test_summary)
  local v_names, s_names = {}, {}
  for k, _ in pairs(M.V) do v_names[#v_names + 1] = k end
  for k, _ in pairs(M.S) do s_names[#s_names + 1] = k end
  local deferred = {}
  for i = 1, #M.ARTICLE_MAP do
    if M.ARTICLE_MAP[i].kind == "deferred_marker" then deferred[#deferred + 1] = M.ARTICLE_MAP[i].article end
  end
  local assumptions = {}
  for i, a in ipairs(M.assumption_ledger()) do assumptions[i] = a.code end
  return ok({
    dialect = M.DIALECT, schema = M.SCHEMA, value_enum = sorted_strings(v_names), status_enum = sorted_strings(s_names),
    deferred_articles = deferred, assumption_codes = assumptions,
    resource_transitions = M.canon(M.RESOURCE_TRANSITIONS).value, consultation_transitions = M.canon(M.CONSULTATION_TRANSITIONS).value,
    tests_passed = test_summary.passed, tests_failed = test_summary.failed,
    note = "Replacing enums with booleans, ledgers with current state, or host boundaries with equipment flags fails acceptance.",
  }, {}, {})
end

return M
