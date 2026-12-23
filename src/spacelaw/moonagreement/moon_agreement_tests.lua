-- SPDX-License-Identifier: MIT OR Apache-2.0
-- Acceptance tests and golden vectors for the Moon Agreement model. Run from this folder with Lua 5.4:  lua moon_agreement_tests.lua
-- Golden dates were computed independently with a separate calendar implementation. Party and deposit dates come from the UN Treaty
-- Collection status page for the Agreement (status as at 2026-12-03). The 2016 list comes from the supplied text.

local M = dofile("moon_agreement_model.lua")
local V, S = M.V, M.S

setmetatable(_G, {
  __newindex = function(_, k) error("global write: " .. tostring(k), 2) end,
  __index = function(_, k) error("global read: " .. tostring(k), 2) end,
})

local tests, names = {}, {}
local function T(name, fn)
  tests[#tests + 1] = { name = name, fn = fn }
  names[name] = true
end
local function check(cond, msg)
  if not cond then error(msg or "check failed", 2) end
end
local function same(got, want, msg)
  if got ~= want then error((msg or "mismatch") .. ": expected " .. tostring(want) .. " got " .. tostring(got), 2) end
end
local function list_same(got, want, msg)
  same(#got, #want, (msg or "list") .. " length")
  for i = 1, #want do same(got[i], want[i], (msg or "list") .. " item " .. i) end
end
local function has(list, item)
  for i = 1, #list do
    if list[i] == item then return true end
  end
  return false
end

-- golden day numbers (days since 1970-01-01)
local D = {
  d1981_05_26 = 4163, d1981_11_09 = 4330, d1981_11_12 = 4333, d1983_02_17 = 4795, d1984_06_11 = 5275, d1984_07_11 = 5305,
  d1985_07_10 = 5669, d1985_07_11 = 5670, d1989_07_11 = 7131, d1994_07_11 = 8957, d2012_07_18 = 15539, d2012_08_17 = 15569,
  d2018_01_19 = 17550, d2018_02_18 = 17580, d2023_01_05 = 19362, d2024_01_04 = 19726, d2024_01_05 = 19727,
  d2024_02_29 = 19782, d2025_02_28 = 20147,
}

T("dialect_is_pinned_to_lua_5_4", function()
  same(M.check_dialect().status, S.OK)
  same(math.type(1), "integer")
end)

T("no_global_reads_or_writes", function()
  local f = load("probe_global = 1")
  check(not pcall(f), "a global write was not stopped")
end)

T("every_function_returns_one_complete_result_table", function()
  local samples = {
    M.scope_check({ body = "MOON", specific_norms_in_force = V.NO }),
    M.title_after_removal("IN_PLACE"),
    M.canon({ a = 1 }),
    M.consultation_transition("REQUESTED", "enter"),
    M.landing_notice_check(V.YES, V.YES),
  }
  local keys = { "status", "value", "error", "articles", "assumptions", "schema", "provenance" }
  for i = 1, #samples do
    for j = 1, #keys do check(samples[i][keys[j]] ~= nil, "missing " .. keys[j]) end
  end
  same(select("#", M.scope_check({ body = "EARTH", specific_norms_in_force = V.NO })), 1)
end)

T("canon_golden_map_sorted_bytewise", function()
  same(M.canon({ b = "x", a = 1 }).value, "m2:s1:ai1;s1:bs1:x")
  same(M.canon({ a = 1, B = 2 }).value, "m2:s1:Bi2;s1:ai1;")
end)
T("canon_golden_arrays_and_nesting", function()
  same(M.canon({ 1, 2 }).value, "a2:i1;i2;")
  same(M.canon({}).value, "a0:")
  same(M.canon({ k = { "\u{E9}" } }).value, "m1:s1:ka1:s2:\u{E9}")
  same(M.canon({ z = { y = { 1 }, x = "\u{E9}" }, a = -5 }).value, "m2:s1:ai-5;s1:zm2:s1:xs2:\u{E9}s1:ya1:i1;")
end)
T("canon_ignores_insertion_order", function()
  local t1, t2 = {}, {}
  for i = 1, 20 do t1["k" .. i] = i end
  for i = 20, 1, -1 do t2["k" .. i] = i end
  same(M.canon(t1).value, M.canon(t2).value)
end)
T("canon_rejects_invalid_utf8", function()
  local r = M.canon("\xff")
  same(r.status, S.ERROR)
  same(r.error, "INVALID_UTF8")
end)
T("canon_rejects_floats_booleans_metatables_holes_and_mixed_keys", function()
  same(M.canon(1.5).error, "FLOAT_FORBIDDEN")
  same(M.canon(true).error, "TYPE_FORBIDDEN")
  same(M.canon(setmetatable({}, {})).error, "METATABLE_FORBIDDEN")
  same(M.canon({ [1] = 1, [3] = 3 }).error, "ARRAY_HOLES")
  same(M.canon({ 1, a = 2 }).error, "MIXED_KEYS")
end)

T("calendar_golden_values_and_round_trip", function()
  same(M.days_from_civil(1970, 1, 1), 0)
  same(M.days_from_civil(1984, 7, 11), D.d1984_07_11)
  same(M.days_from_civil(2024, 2, 29), D.d2024_02_29)
  same(M.days_from_civil(2023, 2, 29), nil)
  for z = -1000, 30000, 7 do
    local y, m, d = M.civil_from_days(z)
    same(M.days_from_civil(y, m, d), z)
  end
end)

T("agreement_enters_into_force_thirty_days_after_the_fifth_deposit", function()
  local deposits = { D.d1984_06_11, D.d1981_05_26, D.d1983_02_17, D.d1981_11_12, D.d1981_11_09 }
  same(M.agreement_eif_day(deposits).value, D.d1984_07_11)
  same(M.agreement_eif_day({ 1, 2, 3, 4 }).status, S.UNKNOWN)
end)
T("party_start_after_entry_into_force_is_deposit_plus_thirty", function()
  same(M.party_start_day(D.d2018_01_19, D.d1984_07_11).value, D.d2018_02_18)
  same(M.party_start_day(D.d2012_07_18, D.d1984_07_11).value, D.d2012_08_17)
end)
T("party_deposited_before_entry_into_force_starts_on_it", function()
  same(M.party_start_day(D.d1981_11_12, D.d1984_07_11).value, D.d1984_07_11)
end)
T("withdrawal_takes_effect_one_year_after_receipt", function()
  same(M.withdrawal_effective_day(D.d2023_01_05).value, D.d2024_01_05)
  local rec = { name = "SA", deposit_day = D.d2012_07_18, withdrawal_receipt_day = D.d2023_01_05 }
  same(M.party_on(rec, D.d2024_01_04, D.d1984_07_11).value, V.YES)
  same(M.party_on(rec, D.d2024_01_05, D.d1984_07_11).value, V.NO)
  same(M.party_on(rec, 15568, D.d1984_07_11).value, V.NO)
end)
T("withdrawal_notice_waits_for_the_first_anniversary", function()
  same(M.withdrawal_notice_allowed(D.d1985_07_10, D.d1984_07_11).status, S.DENIED)
  same(M.withdrawal_notice_allowed(D.d1985_07_11, D.d1984_07_11).status, S.OK)
end)
T("one_year_after_29_february_is_28_february_and_is_declared", function()
  same(M.add_years(D.d2024_02_29, 1), D.d2025_02_28)
  check(has(M.withdrawal_effective_day(D.d2024_02_29).assumptions, "A3_FEB29_TO_FEB28"))
end)
T("same_party_count_with_different_members_is_visible", function()
  local y2016 = { "AU", "AT", "BE", "CL", "KZ", "KW", "LB", "MX", "MA", "NL", "PK", "PE", "PH", "SA", "TR", "UY", "VE" }
  local y2026 = { "AM", "AU", "AT", "BE", "CL", "KZ", "KW", "LB", "MX", "MA", "NL", "PK", "PE", "PH", "TR", "UY", "VE" }
  local r = M.party_diff(y2016, y2026).value
  same(r.count_a, 17)
  same(r.count_b, 17)
  list_same(r.added, { "AM" })
  list_same(r.removed, { "SA" })
end)

T("amendment_binds_only_accepting_parties_and_fragments_the_text", function()
  local five = function(_) return 5 end
  local acc = { { party = "AU", day = 100 }, { party = "AT", day = 110 }, { party = "BE", day = 120 }, { party = "CL", day = 130 } }
  local r = M.amendment_force_days(acc, five)
  same(r.status, S.OK)
  same(r.value.AU, 120)
  same(r.value.AT, 120)
  same(r.value.BE, 120)
  same(r.value.CL, 130)
  same(r.value.KZ, nil)
  local amendments = { { id = "AMD-1", force_days = r.value } }
  list_same(M.applicable_amendments("AU", amendments, 125).value, { "AMD-1" })
  list_same(M.applicable_amendments("CL", amendments, 125).value, {})
  list_same(M.applicable_amendments("CL", amendments, 130).value, { "AMD-1" })
  list_same(M.applicable_amendments("KZ", amendments, 9999).value, {})
end)
T("amendment_without_a_majority_enters_into_force_for_nobody", function()
  local r = M.amendment_force_days({ { party = "AU", day = 1 }, { party = "AT", day = 2 } }, function(_) return 5 end)
  same(r.status, S.UNKNOWN)
  same(next(r.value), nil)
  same(M.amendment_force_days({ { party = "AU", day = 1 }, { party = "AU", day = 2 } }, function(_) return 5 end).status, S.ERROR)
end)
T("review_conference_needs_five_years_one_third_and_a_majority", function()
  local eif = D.d1984_07_11
  same(M.review_conference_check(eif, D.d1989_07_11 - 1, 17, 6, 9).error, "BEFORE_FIVE_YEARS")
  same(M.review_conference_check(eif, D.d1989_07_11, 17, 6, 9).status, S.OK)
  same(M.review_conference_check(eif, D.d1989_07_11, 17, 5, 9).error, "BELOW_ONE_THIRD_OF_PARTIES")
  same(M.review_conference_check(eif, D.d1989_07_11, 17, 6, 8).error, "NO_MAJORITY_CONCURRENCE")
  same(M.general_assembly_agenda_day(eif).value, D.d1994_07_11)
end)
T("six_authentic_texts_have_no_precedence", function()
  local texts = { AR = "a", ES = "b", FR = "c", RU = "d", ZH = "e", EN = "f" }
  same(M.language_check({ preferred = V.NOT_APPLICABLE, texts = texts, divergence = V.NO }).status, S.OK)
  same(M.language_check({ preferred = "EN", texts = texts, divergence = V.NO }).error, "NO_PRECEDENCE_AMONG_AUTHENTIC_TEXTS")
  local partial = { AR = "a", ES = "b", FR = "c", ZH = "e", EN = "f" }
  local r = M.language_check({ preferred = V.NOT_APPLICABLE, texts = partial, divergence = V.NO })
  same(r.status, S.UNKNOWN)
  list_same(r.value.missing, { "RU" })
  same(M.language_check({ preferred = V.NOT_APPLICABLE, texts = texts, divergence = V.YES }).error, "DIVERGENCE_REVIEW")
  same(M.language_check({ preferred = V.NOT_APPLICABLE, texts = texts, divergence = V.UNKNOWN }).error, "DIVERGENCE_UNKNOWN")
end)

T("scope_boundaries_are_explicit", function()
  local function s(body, norms) return M.scope_check({ body = body, specific_norms_in_force = norms }) end
  same(s("MOON", V.NO).status, S.OK)
  same(s("ORBIT_OR_TRAJECTORY_OF_MOON", V.NO).status, S.OK)
  same(s("OTHER_SOLAR_SYSTEM_BODY", V.NO).status, S.OK)
  same(s("OTHER_SOLAR_SYSTEM_BODY", V.YES).status, S.NOT_APPLICABLE)
  same(s("OTHER_SOLAR_SYSTEM_BODY", V.UNKNOWN).status, S.UNKNOWN)
  same(s("EARTH", V.NO).status, S.NOT_APPLICABLE)
  same(s("NATURAL_MATERIAL_ON_EARTH_SURFACE", V.NO).status, S.NOT_APPLICABLE)
  same(s("OUTSIDE_SOLAR_SYSTEM", V.NO).status, S.NOT_APPLICABLE)
  for _, body in ipairs({ "MOVED_ASTEROID", "RETURNED_MATERIAL", "ARTIFICIAL_TRAJECTORY" }) do
    same(s(body, V.NO).error, "BOUNDARY_NO_PRECEDENCE_RULE")
  end
  same(s("PLUTO_GUESS", V.NO).status, S.ERROR)
end)
T("named_military_acts_are_denied_and_relabelled_dual_use_is_flagged", function()
  local function a(act, d, o) return M.activity_classification({ act = act, declared_function = d, observed_function = o }) end
  same(a("WMD_PLACEMENT", "SCIENCE", "SCIENCE").status, S.DENIED)
  same(a("MILITARY_BASE", "SCIENCE", "SCIENCE").status, S.DENIED)
  same(a("MILITARY_PERSONNEL_FOR_PEACEFUL_PURPOSE", "SCIENCE", "SCIENCE").status, S.OK)
  same(a("DUAL_USE_EQUIPMENT", "SCIENCE", "DEFENSE").status, S.UNKNOWN)
  same(a("DUAL_USE_EQUIPMENT", "SCIENCE", "SCIENCE").status, S.OK)
  same(a("DUAL_USE_EQUIPMENT", "DEFENSE", "DEFENSE").status, S.UNKNOWN)
  same(a("DUAL_USE_EQUIPMENT", "UNKNOWN", "UNKNOWN").status, S.UNKNOWN)
end)
T("disclosure_timing_is_unknown_without_a_caller_policy", function()
  same(M.notification_timeliness(10, V.NOT_YET_NOTIFIED, 5).error, "NOT_YET_NOTIFIED")
  same(M.notification_timeliness(10, 12, V.UNKNOWN).error, "TIMELINESS_UNDEFINED_BY_TEXT")
  same(M.notification_timeliness(10, 12, 5).status, S.OK)
  same(M.notification_timeliness(10, 20, 5).status, S.DENIED)
  same(M.radioactive_notice_check(100, 90).status, S.OK)
  same(M.radioactive_notice_check(100, 100).status, S.UNKNOWN)
  same(M.radioactive_notice_check(100, V.NOT_YET_NOTIFIED).status, S.UNKNOWN)
end)
T("periodic_reports_follow_thirty_day_steps_then_become_undefined", function()
  same(M.periodic_report_due(0, 0, 30, 183).value, "NOT_DUE")
  same(M.periodic_report_due(0, 0, 31, 183).value, "DUE")
  same(M.periodic_report_due(0, 10, 35, 183).value, "NOT_DUE")
  same(M.periodic_report_due(0, 10, 200, 183).error, "SIGNIFICANT_ADDITIONS_UNDEFINED")
end)
T("resource_threshold_is_unknown_until_the_caller_supplies_one", function()
  local none = { sample_limit_ug = V.UNKNOWN, mission_support_limit_ug = V.UNKNOWN }
  same(M.classify_removal(5, "SCIENTIFIC_SAMPLE", none).error, "NO_QUANTITY_THRESHOLD_IN_TEXT")
  local lim = { sample_limit_ug = V.UNKNOWN, mission_support_limit_ug = 1000 }
  same(M.classify_removal(1000, "MISSION_SUPPORT", lim).status, S.OK)
  same(M.classify_removal(1001, "MISSION_SUPPORT", lim).error, "EXCEEDS_CALLER_LIMIT")
  check(has(M.classify_removal(1000, "MISSION_SUPPORT", lim).assumptions, "A5_CALLER_POLICY_NOT_TREATY"))
  same(M.classify_removal(5, "EXPLOITATION", lim).status, S.DEFERRED)
end)
T("resource_transitions_are_table_driven_with_named_errors", function()
  same(M.resource_transition("IN_PLACE", "collect_sample", {}).value, "SAMPLED")
  same(M.resource_transition("SAMPLED", "remove", {}).value, "REMOVED")
  same(M.resource_transition("REMOVED", "transfer", {}).value, "TRANSFERRED")
  same(M.resource_transition("TRANSFERRED", "collect_sample", {}).error, "NO_TRANSITION:TRANSFERRED|collect_sample")
end)
T("invariant_deferred_regime_is_not_permission_to_exploit", function()
  local r = M.resource_transition("IN_PLACE", "exploit", { regime_state = V.UNKNOWN })
  same(r.status, S.DEFERRED)
  same(r.value, "IN_PLACE")
  same(M.resource_transition("IN_PLACE", "exploit", { regime_state = V.NO }).status, S.DEFERRED)
  local yes = M.resource_transition("IN_PLACE", "exploit", { regime_state = V.YES })
  same(yes.value, "EXPLOITED")
  check(has(yes.assumptions, "A11_REGIME_CONTENT_NOT_MODELLED"))
end)
T("invariant_sample_disposal_is_not_resource_title", function()
  same(M.title_after_removal("IN_PLACE").status, S.DENIED)
  same(M.title_after_removal("SAMPLED").value, "AT_DISPOSAL_FOR_SCIENCE")
  same(M.title_after_removal("REMOVED").value, "UNDETERMINED_BY_TEXT")
  same(M.title_after_removal("TRANSFERRED").status, S.UNKNOWN)
  same(M.title_after_removal("MOON_DUST").status, S.ERROR)
end)
T("invariant_common_heritage_is_not_an_allocation_formula", function()
  local r = M.allocation_formula()
  same(r.status, S.UNKNOWN)
  same(r.value, "NOT_DEFINED_BY_TEXT")
end)
T("invariant_station_area_is_not_ownership", function()
  local function st(req, claimed, access)
    return M.station_check({ required_area_m2 = req, claimed_area_m2 = claimed, access_impeded = access })
  end
  local cases = { st(100, 100, V.NO), st(100, 101, V.NO), st(V.UNKNOWN, 50, V.NO), st(100, 50, V.YES), st(100, 50, V.UNKNOWN) }
  same(cases[1].status, S.OK)
  same(cases[2].error, "EXCEEDS_DECLARED_REQUIRED_AREA")
  same(cases[3].error, "REQUIRED_AREA_NOT_DECLARED")
  same(cases[4].error, "IMPEDES_FREE_ACCESS")
  same(cases[5].status, S.UNKNOWN)
  for i = 1, #cases do same(cases[i].value.ownership_effect, "NONE") end
  same(M.annual_report_status(100, 466).value.title_effect, "NONE")
  same(M.annual_report_status(100, 465).value, "CURRENT")
  same(M.annual_report_status(V.NOT_YET_NOTIFIED, 5).status, S.UNKNOWN)
end)
T("interference_triggers_consultation_not_a_stop", function()
  same(M.interference_check(V.YES).value, "CONSULTATION_REQUIRED")
  same(M.interference_check(V.NO).value, "NONE")
  same(M.interference_check(V.UNKNOWN).status, S.UNKNOWN)
end)
T("shelter_without_compatible_care_is_not_shelter", function()
  local r = M.shelter_check({ "POWER", "MEDICATION", "COMPANION_CONTINUITY" }, { "POWER", "ATMOSPHERE" })
  same(r.status, S.DENIED)
  list_same(r.value.missing, { "COMPANION_CONTINUITY", "MEDICATION" })
  same(M.shelter_check({ "POWER" }, { "POWER" }).status, S.OK)
  same(M.shelter_check({}, { "POWER" }).error, "NEEDS_NOT_STATED")
  same(M.shelter_check({ "WARMTH" }, {}).status, S.ERROR)
end)
T("emergency_access_is_denied_for_integrated_systems", function()
  local function e(cat, threat) return M.emergency_use_check({ object_category = cat, threat_to_human_life = threat, notified = V.NOT_YET_NOTIFIED }) end
  local ok_r = e("EQUIPMENT", V.YES)
  same(ok_r.status, S.OK)
  same(ok_r.value.notification_state, V.NOT_YET_NOTIFIED)
  same(ok_r.value.prompt_deadline, "UNDEFINED_BY_TEXT")
  for _, cat in ipairs({ "BODY_INTEGRATED_SYSTEM", "COMPANION_INTERFACE", "LIFE_SUPPORT_DEPENDENCY", "PERSONNEL" }) do
    same(e(cat, V.YES).error, "NOT_EQUIPMENT_UNDER_MODEL")
  end
  same(e("EQUIPMENT", V.NO).status, S.DENIED)
  same(e("EQUIPMENT", V.UNKNOWN).status, S.UNKNOWN)
  same(e("TELEPORTER", V.YES).status, S.ERROR)
end)
T("invariant_jurisdiction_is_not_bodily_ownership", function()
  local p = M.jurisdiction_check("PERSONNEL")
  same(p.status, S.OK)
  same(p.value.body_ownership, "NONE")
  same(p.value.ownership_effect_of_presence, "NONE")
  local b = M.jurisdiction_check("BODY_INTEGRATED_SYSTEM")
  same(b.status, S.UNKNOWN)
  same(b.value.reclassify_as_equipment, V.DENIED)
  same(b.value.body_ownership, "NONE")
  same(M.jurisdiction_check("EQUIPMENT").status, S.OK)
  same(M.jurisdiction_check("CLOUD").status, S.ERROR)
end)
T("landing_notice_needs_both_recipients", function()
  same(M.landing_notice_check(V.YES, V.YES).status, S.OK)
  same(M.landing_notice_check(V.YES, V.NO).status, S.DENIED)
  same(M.landing_notice_check(V.YES, V.NOT_YET_NOTIFIED).status, S.UNKNOWN)
end)
T("non_state_actors_are_not_forced_into_state_personnel_or_equipment", function()
  local function a(t) return M.actor_check(t) end
  same(a({ actor_type = "STATE_PARTY" }).status, S.OK)
  same(a({ actor_type = "NON_GOVERNMENTAL_ENTITY", authorizing_state = "XX", supervision = V.YES }).status, S.OK)
  same(a({ actor_type = "NON_GOVERNMENTAL_ENTITY", authorizing_state = V.NOT_YET_NOTIFIED, supervision = V.YES }).status, S.UNKNOWN)
  same(a({ actor_type = "NON_GOVERNMENTAL_ENTITY", authorizing_state = "XX", supervision = V.NO }).status, S.DENIED)
  same(a({ actor_type = "NATURAL_PERSON", authorizing_state = V.NO, supervision = V.YES }).status, S.DENIED)
  local host = a({ actor_type = "AUGMENTED_HOST" })
  same(host.error, "NOT_REPRESENTED_BY_TEXT")
  same(host.value.forced_category, "NONE")
  same(host.value.category_preserved, "AUGMENTED_HOST")
  same(a({ actor_type = "COMPANION_SYSTEM" }).status, S.UNKNOWN)
  same(a({ actor_type = "UNRECOGNIZED_ACTOR" }).status, S.UNKNOWN)
  same(a({ actor_type = "INTERGOVERNMENTAL_ORG", igo_declaration = V.YES, majority_parties_to_both = V.YES }).status, S.OK)
  same(a({ actor_type = "INTERGOVERNMENTAL_ORG", igo_declaration = V.NO, majority_parties_to_both = V.YES }).status, S.DENIED)
  same(a({ actor_type = "INTERGOVERNMENTAL_ORG", igo_declaration = V.UNKNOWN, majority_parties_to_both = V.YES }).status, S.UNKNOWN)
  same(a({ actor_type = "SPIRIT" }).status, S.ERROR)
end)
T("inspection_notice_boundary_and_host_boundary", function()
  local policy = { reasonable_notice_days = 7 }
  local function i(scope, days) return M.inspection_check({ scope = scope, notice_days = days, safety_precautions = V.YES }, policy) end
  same(i("FACILITY_EXTERIOR", 7).status, S.OK)
  same(i("FACILITY_INTERIOR_OPERATIONAL", 6).error, "NOTICE_BELOW_DECLARED_REASONABLE")
  for _, scope in ipairs({ "HOST_RAW_SIGNALS", "PRIVATE_HABITAT_ZONE", "CONSENT_SCOPE_INTERNALS" }) do
    local r = i(scope, 365)
    same(r.status, S.DENIED)
    same(r.value, "CORRECTED_INTENT_AND_TELEMETRY_FRAMES_ONLY")
  end
  same(M.inspection_check({ scope = "FACILITY_EXTERIOR", notice_days = 30, safety_precautions = V.YES }, { reasonable_notice_days = V.UNKNOWN }).status, S.UNKNOWN)
  same(M.inspection_check({ scope = "FACILITY_EXTERIOR", notice_days = 30, safety_precautions = V.UNKNOWN }, policy).status, S.UNKNOWN)
  same(i("ROOF_OF_THE_WORLD", 30).status, S.ERROR)
end)
T("invariant_consultation_is_not_an_interim_stop", function()
  local state = "REQUESTED"
  for _, event in ipairs({ "enter", "no_settlement", "seek_assistance", "close" }) do
    local r = M.consultation_transition(state, event)
    same(r.status, S.OK)
    same(r.value.interim_stop, "NONE_UNDER_TEXT")
    state = r.value.state
  end
  same(state, "CLOSED_WITHOUT_SETTLEMENT")
  same(M.consultation_transition("SETTLED", "enter").error, "NO_TRANSITION:SETTLED|enter")
  local acts = { { id = "B", day = 150 }, { id = "A", day = 120 }, { id = "Z", day = 50 } }
  list_same(M.activities_during_consultation(100, V.UNKNOWN, acts).value, { "A", "B" })
  list_same(M.activities_during_consultation(100, 130, acts).value, { "A" })
end)
T("invariant_notification_is_not_consent", function()
  same(M.notification_timeliness(1, 2, 5).value.consent_effect, "NONE")
  same(M.notification_timeliness(1, V.NOT_YET_NOTIFIED, 5).value.consent_effect, "NONE")
end)

T("ledgers_are_append_only_and_typed", function()
  local l0 = M.new_ledger("station").value
  local ev = { station_id = "S1", operator = "XX", claimed_area_m2 = 10, required_area_m2 = 12, access_impeded = V.NO, ownership_effect = "NONE" }
  local r = M.ledger_append(l0, ev)
  same(r.status, S.OK)
  same(#l0.events, 0)
  same(#r.value.events, 1)
  same(r.value.events[1].seq, 1)
  local broken = { claimed_area_m2 = 10, required_area_m2 = 12, access_impeded = V.NO, ownership_effect = "NONE" }
  same(M.ledger_append(l0, broken).error, "MISSING_FIELD:operator")
  same(M.ledger_append(l0, { station_id = "S1", claimed_area_m2 = 10, required_area_m2 = 12, access_impeded = V.NO, ownership_effect = "NONE", operator = "XX", seq = 9 }).error, "UNKNOWN_FIELD:seq")
  ev.ownership_effect = "OWNED"
  same(M.ledger_append(l0, ev).error, "BAD_VALUE:ownership_effect")
  same(M.new_ledger("secrets").error, "UNKNOWN_REGISTRY")
end)
T("party_status_is_derived_from_events", function()
  local l = M.new_ledger("party_status").value
  l = M.ledger_append(l, { party = "SA", event = "DEPOSIT", day = D.d2012_07_18 }).value
  l = M.ledger_append(l, { party = "SA", event = "WITHDRAWAL_NOTICE_RECEIVED", day = D.d2023_01_05 }).value
  l = M.ledger_append(l, { party = "AM", event = "DEPOSIT", day = D.d2018_01_19 }).value
  local sa, am, none = M.party_record(l, "SA"), M.party_record(l, "AM"), M.party_record(l, "ZZ")
  same(sa.deposit_day, D.d2012_07_18)
  same(sa.withdrawal_receipt_day, D.d2023_01_05)
  same(am.withdrawal_receipt_day, V.NOT_APPLICABLE)
  same(none.deposit_day, V.NOT_YET_NOTIFIED)
  same(M.party_on(none, 99999, D.d1984_07_11).status, S.UNKNOWN)
  same(M.party_on(am, D.d2018_02_18, D.d1984_07_11).value, V.YES)
  same(M.party_on(am, D.d2018_02_18 - 1, D.d1984_07_11).value, V.NO)
end)

T("every_article_maps_to_a_rule_and_no_article_maps_to_a_note", function()
  same(#M.ARTICLE_MAP, 21)
  for i = 1, 21 do
    local a = M.ARTICLE_MAP[i]
    same(a.article, i)
    check(has(M.ARTICLE_KINDS, a.kind), "bad kind for article " .. i)
    if a.kind == "deferred_marker" then
      check(#a.reason > 0 and a.reason ~= M.NONE, "deferred marker needs a reason: " .. i)
    else
      same(type(M[a.handler]), "function", "handler for article " .. i)
    end
  end
end)
T("every_invariant_is_encoded_as_schema_field_guard_and_named_test", function()
  check(#M.INVARIANTS >= 7)
  for i = 1, #M.INVARIANTS do
    local inv = M.INVARIANTS[i]
    check(M.REGISTRIES[inv.registry] ~= nil and M.REGISTRIES[inv.registry][inv.field] ~= nil, "schema field for " .. inv.name)
    same(type(M[inv.guard]), "function", "guard for " .. inv.name)
    check(names["invariant_" .. inv.name], "named test for " .. inv.name)
  end
end)
T("reimplementation_report_carries_the_assumption_ledger", function()
  local r = M.reimplementation_report({ passed = 1, failed = 0 })
  same(r.status, S.OK)
  same(r.value.dialect, "Lua 5.4")
  check(#r.value.assumption_codes >= 14)
  list_same(r.value.deferred_articles, { 2, 4 })
  check(r.value.resource_transitions ~= nil and r.value.consultation_transitions ~= nil)
  check(has(r.value.value_enum, "NOT_YET_NOTIFIED") and has(r.value.value_enum, "UNKNOWN") and has(r.value.value_enum, "DENIED"))
end)

local passed, failed = 0, 0
for i = 1, #tests do
  local good, err = pcall(tests[i].fn)
  if good then
    passed = passed + 1
    print("PASS " .. tests[i].name)
  else
    failed = failed + 1
    print("FAIL " .. tests[i].name .. " :: " .. tostring(err))
  end
end
print(string.format("%d passed, %d failed", passed, failed))
os.exit(failed == 0 and 0 or 1)
