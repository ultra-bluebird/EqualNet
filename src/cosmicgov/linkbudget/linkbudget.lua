local M = {}

local C   = 299792458.0
local H   = 6.62607015e-34
local KB  = 1.380649e-23
local LY  = 9.4607304725808e15
local PI  = math.pi

M.CLASS = {
  BEACON = "BEACON", TIMING = "TIMING", STORE_FORWARD = "STORE_FORWARD",
  ARCHIVE = "ARCHIVE", LISTENING = "LISTENING",
  REALTIME_CONTROL = "REALTIME_CONTROL", POWER_GRID = "POWER_GRID",
}

local function require_positive(spec, fields)
  for _, f in ipairs(fields) do
    local v = spec[f]
    if type(v) ~= "number" or v ~= v or v <= 0 then
      return false, "invalid or missing field: " .. f
    end
  end
  return true
end

function M.validate(spec)
  if spec.class == M.CLASS.POWER_GRID or spec.class == M.CLASS.REALTIME_CONTROL then
    return true
  end
  if spec.channel == "RADIO" then
    return require_positive(spec, { "distance_m", "wavelength_m", "tx_power_w",
      "tx_gain", "rx_area_m2", "noise_temp_k", "bandwidth_hz", "integration_s" })
  elseif spec.channel == "OPTICAL" then
    return require_positive(spec, { "distance_m", "wavelength_m", "tx_power_w",
      "tx_aperture_m", "tx_efficiency", "rx_area_m2", "bits_per_photon", "integration_s" })
  end
  return false, "channel must be RADIO or OPTICAL"
end

function M.eirp_radio(spec) return spec.tx_power_w * spec.tx_gain end

function M.optical_gain(spec)
  local x = PI * spec.tx_aperture_m / spec.wavelength_m
  return spec.tx_efficiency * x * x
end

function M.flux(eirp, d) return eirp / (4 * PI * d * d) end

function M.thermal_noise(T, B) return KB * T * B end

function M.photon_energy(lambda) return H * C / lambda end

function M.friis_rx(spec)
  local lam = spec.wavelength_m
  local gr = 4 * PI * spec.rx_area_m2 / (lam * lam)
  local path = (lam / (4 * PI * spec.distance_m)) ^ 2
  return spec.tx_power_w * spec.tx_gain * gr * path
end

local function radio(spec)
  local eirp = M.eirp_radio(spec)
  local fl = M.flux(eirp, spec.distance_m)
  local rx = fl * spec.rx_area_m2
  local n = M.thermal_noise(spec.noise_temp_k, spec.bandwidth_hz)
  local snr = rx / n
  local bps = spec.bandwidth_hz * math.log(1 + snr) / math.log(2)
  return { eirp_w = eirp, flux_w_m2 = fl, rx_power_w = rx, noise_w = n,
           snr = snr, photons_per_s = 0, bits_per_s = bps }
end

local function optical(spec)
  local g = M.optical_gain(spec)
  local eirp = spec.tx_power_w * g
  local fl = M.flux(eirp, spec.distance_m)
  local rx = fl * spec.rx_area_m2
  local ep = M.photon_energy(spec.wavelength_m)
  local pps = rx / ep
  local bg_pps = (spec.background_w or 0) / ep
  local sig = pps
  local bps = sig * spec.bits_per_photon
  local snr = bg_pps > 0 and (sig / bg_pps) or math.huge
  return { eirp_w = eirp, flux_w_m2 = fl, rx_power_w = rx,
           noise_w = spec.background_w or 0, snr = snr,
           photons_per_s = pps, bits_per_s = bps }
end

local function verdict_for(spec, r)
  if spec.class == M.CLASS.POWER_GRID then
    return "NOT_APPLICABLE", "stellar power required at every node; not an information service"
  end
  if spec.class == M.CLASS.REALTIME_CONTROL then
    return "INFEASIBLE", "round-trip latency of " ..
      string.format("%.3g", 2 * spec.distance_m / C) .. " s exceeds real-time control"
  end
  local need_bps = ({ BEACON = 1e-6, TIMING = 1e-6, STORE_FORWARD = 1e-3,
                      ARCHIVE = 1e-6, LISTENING = 0 })[spec.class] or 1e-3
  local counts = r.bits_per_s * spec.integration_s
  if r.bits_per_s <= 0 or counts < 1 then
    return "INFEASIBLE", "fewer than one bit delivered in the integration window"
  end
  if r.snr < 1 and spec.channel == "RADIO" then
    return "MARGINAL", "SNR below 1; narrowband or longer integration needed"
  end
  if r.bits_per_s < need_bps then
    return "MARGINAL", "rate below class minimum"
  end
  return "FEASIBLE", "meets class minimum at stated parameters"
end

function M.evaluate(spec)
  local ok, err = M.validate(spec)
  if not ok then
    return nil, err
  end
  local r
  if spec.class == M.CLASS.POWER_GRID or spec.class == M.CLASS.REALTIME_CONTROL then
    r = { eirp_w = 0, flux_w_m2 = 0, rx_power_w = 0, noise_w = 0, snr = 0,
          photons_per_s = 0, bits_per_s = 0 }
  elseif spec.channel == "RADIO" then
    r = radio(spec)
  else
    r = optical(spec)
  end
  r.energy_per_bit_j = (r.bits_per_s > 0) and (spec.tx_power_w / r.bits_per_s) or math.huge
  r.verdict, r.notes = verdict_for(spec, r)
  r.spec = spec
  return r
end

function M.report(r)
  local s = r.spec
  local lines = {
    string.format("link: %s [%s, %s]", s.name or "unnamed", s.channel or "-", s.class),
    string.format("distance: %.4g m (%.4g ly)  wavelength: %.4g m", s.distance_m or 0, (s.distance_m or 0) / LY, s.wavelength_m or 0),
    string.format("tx power: %.4g W  eirp: %.4g W", s.tx_power_w or 0, r.eirp_w),
    string.format("rx area: %.4g m2  integration: %.4g s", s.rx_area_m2 or 0, s.integration_s or 0),
    string.format("flux: %.4g W/m2  rx power: %.4g W  noise: %.4g W", r.flux_w_m2, r.rx_power_w, r.noise_w),
    string.format("snr: %.4g  photons/s: %.4g", r.snr, r.photons_per_s),
    string.format("rate: %.4g bit/s  energy/bit: %.4g J", r.bits_per_s, r.energy_per_bit_j),
    string.format("verdict: %s (%s)", r.verdict, r.notes),
  }
  return table.concat(lines, "\n")
end

M.PROXIMA_M = 4.0e16

function M.presets()
  return {
    { name = "Proxima radio narrowband", channel = "RADIO", class = "BEACON",
      distance_m = M.PROXIMA_M, wavelength_m = 0.21, tx_power_w = 1e7, tx_gain = 1e7,
      rx_area_m2 = 1e4, noise_temp_k = 20, bandwidth_hz = 1, integration_s = 1 },
    { name = "Proxima radio broadband", channel = "RADIO", class = "STORE_FORWARD",
      distance_m = M.PROXIMA_M, wavelength_m = 0.21, tx_power_w = 1e7, tx_gain = 1e7,
      rx_area_m2 = 1e4, noise_temp_k = 20, bandwidth_hz = 1e6, integration_s = 1 },
    { name = "Proxima optical", channel = "OPTICAL", class = "STORE_FORWARD",
      distance_m = M.PROXIMA_M, wavelength_m = 1e-6, tx_power_w = 1e6,
      tx_aperture_m = 10, tx_efficiency = 1, rx_area_m2 = PI * 25,
      bits_per_photon = 1, background_w = 0, integration_s = 1 },
    { name = "1000 ly optical", channel = "OPTICAL", class = "BEACON",
      distance_m = 1000 * LY, wavelength_m = 1e-6, tx_power_w = 1e6,
      tx_aperture_m = 10, tx_efficiency = 1, rx_area_m2 = PI * 25,
      bits_per_photon = 1, background_w = 0, integration_s = 1 },
    { name = "Galactic centre optical", channel = "OPTICAL", class = "BEACON",
      distance_m = 26000 * LY, wavelength_m = 1e-6, tx_power_w = 1e6,
      tx_aperture_m = 10, tx_efficiency = 1, rx_area_m2 = PI * 25,
      bits_per_photon = 1, background_w = 0, integration_s = 1 },
    { name = "Realtime control at 100 ly", channel = "RADIO", class = "REALTIME_CONTROL",
      distance_m = 100 * LY },
    { name = "Galactic power grid", channel = "RADIO", class = "POWER_GRID",
      distance_m = 100 * LY },
  }
end

function M.run_all()
  local out = {}
  for _, spec in ipairs(M.presets()) do
    local r, err = M.evaluate(spec)
    out[#out + 1] = r and M.report(r) or ("error: " .. tostring(err))
  end
  return table.concat(out, "\n\n")
end

function M.selftest()
  local function near(a, b, tol) return math.abs(a - b) <= tol * math.abs(b) end
  local radio_spec = M.presets()[1]
  local r = M.evaluate(radio_spec)
  assert(near(r.flux_w_m2, 5e-21, 0.05), "flux mismatch")
  assert(near(r.rx_power_w, 5e-17, 0.05), "rx power mismatch")
  assert(near(r.noise_w, 2.76e-22, 0.02), "noise mismatch")
  local rb = M.evaluate(M.presets()[2])
  assert(rb.snr < 1, "broadband must fail")
  local ro = M.evaluate(M.presets()[3])
  assert(ro.photons_per_s > 1e6, "proxima optical photons")
  assert(M.evaluate(M.presets()[6]).verdict == "INFEASIBLE")
  assert(M.evaluate(M.presets()[7]).verdict == "NOT_APPLICABLE")
  return true
end

if arg and arg[0] and arg[0]:match("linkbudget%.lua$") then
  assert(M.selftest())
  print(M.run_all())
end

return M
