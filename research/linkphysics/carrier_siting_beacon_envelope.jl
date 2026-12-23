# SPDX-License-Identifier: MIT OR Apache-2.0
# Carrier stability, ground versus relay siting, beacon detection statistics,
# and terminal power-envelope sensitivity.
# Labels: [established] standard formula, [assumption], [design] proposal.

module CarrierSitingBeaconEnvelope

using Printf
using Random

export CarrierSpec, SiteSpec, EnvelopeAssumptions,
       doppler_drift_rate, optimal_coherent_time, scintillation_width_hz,
       dispersion_smear_s, max_modulation_bw_hz, effective_bandwidth_hz,
       snr_effective_bandwidth, drift_limited_snr, fade_margin_db,
       airmass, atmospheric_transmission, effective_half_angle,
       background_power_w, signal_photon_rate, required_signal_counts,
       max_distance_m, compare_sites,
       poisson_pmf, poisson_upper_tail, threshold_for_false_alarm,
       detection_probability, required_pulse_photons, beacon_design,
       simulate_detection,
       min_radio_power_w, min_optical_power_w, envelope_table, flipped_conclusions,
       required_collection_area_m2, run_checks, report_all

const C = 299792458.0
const H = 6.62607015e-34
const KB = 1.380649e-23
const LY = 9.4607304725808e15
const DISPERSION_CONSTANT = 4.148808e3   # s MHz^2 cm^3 / pc [established]

function pos(name::AbstractString, v::Real)
    isfinite(v) && v > 0 || throw(ArgumentError("$name must be finite and above zero, got $v"))
    return Float64(v)
end

function nonneg(name::AbstractString, v::Real)
    isfinite(v) && v >= 0 || throw(ArgumentError("$name must be finite and not negative, got $v"))
    return Float64(v)
end

photon_energy(wavelength_m) = H * C / pos("wavelength_m", wavelength_m)

# ---------------------------------------------------------------
# Narrowband carrier stability
# ---------------------------------------------------------------

Base.@kwdef struct CarrierSpec
    name::String
    carrier_hz::Float64
    los_accel_m_s2::Float64
    scint_timescale_s::Float64
    dispersion_measure::Float64
    rx_power_w::Float64
    noise_temp_k::Float64
end

doppler_drift_rate(s::CarrierSpec) = pos("carrier_hz", s.carrier_hz) * nonneg("los_accel", s.los_accel_m_s2) / C

function optimal_coherent_time(drift_hz_per_s::Real)
    pos("drift", drift_hz_per_s)
    return drift_hz_per_s^-0.5
end

# Order-of-magnitude broadening of a tone by diffractive scintillation [assumption: width ~ 1/timescale].
scintillation_width_hz(timescale_s::Real) = 1 / pos("timescale_s", timescale_s)

# Delay spread across a modulated signal of width bw_hz at carrier_hz [established dispersion law].
dispersion_smear_s(dm::Real, bw_hz::Real, carrier_hz::Real) =
    2 * DISPERSION_CONSTANT * nonneg("dm", dm) * (bw_hz / 1e6) / (carrier_hz / 1e6)^3

# Largest modulation bandwidth where smear stays below one symbol time (smear <= 1/bw).
function max_modulation_bw_hz(dm::Real, carrier_hz::Real)
    nonneg("dm", dm)
    dm == 0 && return Inf
    nu_mhz = pos("carrier_hz", carrier_hz) / 1e6
    return 1e6 * sqrt(nu_mhz^3 / (2 * DISPERSION_CONSTANT * dm))
end

# Quadrature sum of resolution, drift smear, and scintillation width [assumption: independent terms].
function effective_bandwidth_hz(s::CarrierSpec, t_s::Real)
    pos("t_s", t_s)
    fd = doppler_drift_rate(s)
    sc = scintillation_width_hz(s.scint_timescale_s)
    return sqrt((1 / t_s)^2 + (fd * t_s)^2 + sc^2)
end

snr_effective_bandwidth(s::CarrierSpec, t_s::Real) =
    pos("rx_power_w", s.rx_power_w) / (KB * pos("noise_temp_k", s.noise_temp_k) * effective_bandwidth_hz(s, t_s))

# Uncompensated drift: coherent segments of at most drift^-1/2, then incoherent combining
# [assumption: small-SNR approximation, snr_total = snr_segment * sqrt(segments)].
function drift_limited_snr(s::CarrierSpec, total_s::Real)
    pos("total_s", total_s)
    fd = doppler_drift_rate(s)
    seg = fd > 0 ? min(optimal_coherent_time(fd), total_s) : total_s
    snr_seg = s.rx_power_w * seg / (KB * s.noise_temp_k)
    return snr_seg * sqrt(total_s / seg)
end

# Strong scintillation with exponential intensity statistics [assumption]:
# P(I < x * mean) = 1 - exp(-x).
function fade_margin_db(outage_prob::Real)
    0 < outage_prob < 1 || throw(ArgumentError("outage_prob must be in (0, 1)"))
    return -10 * log10(-log(1 - outage_prob))
end

# ---------------------------------------------------------------
# Ground versus relay siting (optical)
# ---------------------------------------------------------------

Base.@kwdef struct SiteSpec
    name::String
    in_space::Bool
    zenith_transmission::Float64 = 1.0
    elevation_deg::Float64 = 90.0
    fried_r0_m::Float64 = 1.0
    adaptive_optics_residual::Float64 = 1.0
    sky_radiance_w_m2_sr_m::Float64
    filter_bw_m::Float64
    fov_sr::Float64
    pointing_loss_fraction::Float64 = 1.0
end

function airmass(elevation_deg::Real)
    10 <= elevation_deg <= 90 || throw(ArgumentError("elevation_deg must be between 10 and 90 for a plane-parallel model"))
    return 1 / sin(deg2rad(elevation_deg))
end

function atmospheric_transmission(s::SiteSpec)
    s.in_space && return 1.0
    0 < s.zenith_transmission <= 1 || throw(ArgumentError("zenith_transmission must be in (0, 1]"))
    return s.zenith_transmission^airmass(s.elevation_deg)
end

# Ground transmit half-angle: diffraction term plus atmospheric spread of order 2*lambda/(pi*r0),
# scaled by an adaptive-optics residual in (0, 1] [assumption].
function effective_half_angle(s::SiteSpec, theta0_rad::Real, wavelength_m::Real)
    pos("theta0_rad", theta0_rad)
    s.in_space && return theta0_rad
    0 < s.adaptive_optics_residual <= 1 || throw(ArgumentError("adaptive_optics_residual must be in (0, 1]"))
    atm = s.adaptive_optics_residual * 2 * wavelength_m / (pi * pos("fried_r0_m", s.fried_r0_m))
    return sqrt(theta0_rad^2 + atm^2)
end

function background_power_w(s::SiteSpec, rx_area_m2::Real)
    return nonneg("sky_radiance", s.sky_radiance_w_m2_sr_m) * pos("filter_bw_m", s.filter_bw_m) *
           pos("fov_sr", s.fov_sr) * pos("rx_area_m2", rx_area_m2)
end

# Signal photon rate at the far receiver for this transmit site.
function signal_photon_rate(s::SiteSpec, tx_power_w, aperture_m, efficiency, wavelength_m, distance_m, rx_area_m2)
    theta0 = 2 * wavelength_m / (pi * pos("aperture_m", aperture_m))
    theta_eff = effective_half_angle(s, theta0, wavelength_m)
    gain = efficiency * (pi * aperture_m / wavelength_m)^2 * (theta0 / theta_eff)^2
    flux = pos("tx_power_w", tx_power_w) * gain * atmospheric_transmission(s) *
           nonneg("pointing_loss_fraction", s.pointing_loss_fraction) / (4pi * pos("distance_m", distance_m)^2)
    return flux * rx_area_m2 / photon_energy(wavelength_m)
end

# Counts S needed to reach detection significance z over background counts B:
# S / sqrt(S + B) = z  ->  S = (z^2 + sqrt(z^4 + 4 z^2 B)) / 2.
function required_signal_counts(z::Real, background_counts::Real)
    pos("z", z)
    nonneg("background_counts", background_counts)
    return (z^2 + sqrt(z^4 + 4 * z^2 * background_counts)) / 2
end

# Rate scales as 1/d^2, so the farthest distance meeting the count requirement is closed form.
function max_distance_m(rate_at_1m_per_s::Real, background_counts::Real, z::Real, integration_s::Real)
    s_req = required_signal_counts(z, background_counts)
    return sqrt(pos("rate", rate_at_1m_per_s) * pos("integration_s", integration_s) / s_req)
end

function compare_sites(ground::SiteSpec, relay::SiteSpec; tx_power_w, aperture_m, efficiency,
                       wavelength_m, rx_area_m2, z, integration_s)
    rows = NamedTuple[]
    for s in (ground, relay)
        rate1 = signal_photon_rate(s, tx_power_w, aperture_m, efficiency, wavelength_m, 1.0, rx_area_m2)
        bg_counts = background_power_w(s, rx_area_m2) / photon_energy(wavelength_m) * integration_s
        push!(rows, (name = s.name, transmission = atmospheric_transmission(s),
                     rate_at_1m = rate1, background_counts = bg_counts,
                     max_distance_m = max_distance_m(rate1, bg_counts, z, integration_s)))
    end
    return (ground = rows[1], relay = rows[2],
            distance_ratio_relay_over_ground = rows[2].max_distance_m / rows[1].max_distance_m)
end

# ---------------------------------------------------------------
# Beacon detection statistics (Poisson photon receiver)
# ---------------------------------------------------------------

function poisson_pmf(mean::Real, kmax::Int)
    nonneg("mean", mean)
    mean <= 500 || throw(ArgumentError("mean above 500 is outside the supported range"))
    pmf = Vector{Float64}(undef, kmax + 1)
    pmf[1] = exp(-mean)
    for k in 1:kmax
        pmf[k + 1] = pmf[k] * mean / k
    end
    return pmf
end

# P(count >= k) summed directly from the upper side to avoid cancellation.
function poisson_upper_tail(mean::Real, k::Integer)
    k >= 0 || throw(ArgumentError("k must not be negative"))
    kmax = ceil(Int, mean + 12 * sqrt(mean) + k + 40)
    pmf = poisson_pmf(mean, kmax)
    return sum(@view pmf[(k + 1):end])
end

function threshold_for_false_alarm(nb::Real, alpha::Real)
    0 < alpha < 1 || throw(ArgumentError("alpha must be in (0, 1)"))
    k = 0
    while poisson_upper_tail(nb, k) > alpha
        k += 1
        k < 10_000 || throw(DomainError(alpha, "threshold search did not converge"))
    end
    return k
end

detection_probability(ns::Real, nb::Real, k::Integer) = poisson_upper_tail(nonneg("ns", ns) + nb, k)

function required_pulse_photons(nb::Real, k::Integer, target_pd::Real; ns_max::Real = 400.0)
    0 < target_pd < 1 || throw(ArgumentError("target_pd must be in (0, 1)"))
    lo = 1.0e-3
    hi = Float64(ns_max)
    detection_probability(hi, nb, k) >= target_pd || throw(DomainError(target_pd, "unreachable below ns_max"))
    for _ in 1:80
        mid = sqrt(lo * hi)
        if detection_probability(mid, nb, k) < target_pd
            lo = mid
        else
            hi = mid
        end
    end
    return hi
end

# Per-slot false-alarm level uses a union bound over all search trials [design: conservative].
function beacon_design(; avg_photon_rate, nb_per_slot, slot_s, period_s, search_trials,
                         total_false_alarm, target_pd)
    pos("avg_photon_rate", avg_photon_rate)
    pos("period_s", period_s)
    pos("slot_s", slot_s)
    slot_s <= period_s || throw(ArgumentError("slot_s must not exceed period_s"))
    alpha_slot = total_false_alarm / pos("search_trials", search_trials)
    k = threshold_for_false_alarm(nb_per_slot, alpha_slot)
    ns_available = avg_photon_rate * period_s
    ns_needed = required_pulse_photons(nb_per_slot, k, target_pd)
    return (duty_cycle = slot_s / period_s, alpha_slot = alpha_slot, threshold = k,
            ns_available = ns_available, ns_needed = ns_needed,
            meets_target = ns_available >= ns_needed,
            pd_at_available = detection_probability(ns_available, nb_per_slot, k),
            longest_period_s = ns_needed > 0 ? avg_photon_rate^-1 * 0 + (avg_photon_rate > 0 ? 0.0 : 0.0) : 0.0)
end

function poisson_sample(mean::Real, rng::AbstractRNG)
    mean <= 500 || throw(ArgumentError("mean above 500 is outside the supported range"))
    u = rand(rng)
    p = exp(-mean)
    c = p
    k = 0
    while u > c
        k += 1
        p *= mean / k
        c += p
        k < 100_000 || break
    end
    return k
end

# Stated priors: independent Poisson slots, known background mean, fixed threshold.
function simulate_detection(ns::Real, nb::Real, k::Integer, trials::Integer; seed::Integer = 12345)
    trials >= 1 || throw(ArgumentError("trials must be at least 1"))
    rng = MersenneTwister(seed)
    hits = 0
    false_alarms = 0
    for _ in 1:trials
        poisson_sample(ns + nb, rng) >= k && (hits += 1)
        poisson_sample(nb, rng) >= k && (false_alarms += 1)
    end
    return (detection_rate = hits / trials, false_alarm_rate = false_alarms / trials)
end

# ---------------------------------------------------------------
# Terminal power-envelope sensitivity
# ---------------------------------------------------------------

Base.@kwdef struct EnvelopeAssumptions
    radio_gain::Float64 = 1.0e7
    radio_rx_area_m2::Float64 = 1.0e4
    noise_temp_k::Float64 = 20.0
    narrow_bw_hz::Float64 = 1.0
    broad_bw_hz::Float64 = 1.0e6
    optical_aperture_m::Float64 = 10.0
    optical_rx_area_m2::Float64 = pi * 25.0
    wavelength_m::Float64 = 1.0e-6
    wallplug_efficiency::Float64 = 1.0
    solar_irradiance_w_m2::Float64 = 250.0
    pv_efficiency::Float64 = 0.2
end

radio_snr(a::EnvelopeAssumptions, p_w, d_m, bw) =
    p_w * a.radio_gain / (4pi * d_m^2) * a.radio_rx_area_m2 / (KB * a.noise_temp_k * bw)

function optical_rate(a::EnvelopeAssumptions, p_w, d_m)
    g = (pi * a.optical_aperture_m / a.wavelength_m)^2
    return p_w * g / (4pi * d_m^2) * a.optical_rx_area_m2 / photon_energy(a.wavelength_m)
end

min_radio_power_w(a::EnvelopeAssumptions, target_snr, d_m, bw) =
    target_snr * KB * a.noise_temp_k * bw * 4pi * d_m^2 / (a.radio_gain * a.radio_rx_area_m2)

min_optical_power_w(a::EnvelopeAssumptions, target_rate, d_m) =
    target_rate * photon_energy(a.wavelength_m) * 4pi * d_m^2 /
    ((pi * a.optical_aperture_m / a.wavelength_m)^2 * a.optical_rx_area_m2)

required_collection_area_m2(a::EnvelopeAssumptions, electric_power_w) =
    electric_power_w / (a.solar_irradiance_w_m2 * a.pv_efficiency)

function envelope_table(a::EnvelopeAssumptions; levels = (1.0e7, 1.0e8, 1.0e9, 1.0e10))
    0 < a.wallplug_efficiency <= 1 || throw(ArgumentError("wallplug_efficiency must be in (0, 1]"))
    d_prox = 4.0e16
    d_1000 = 1000 * LY
    d_gc = 26000 * LY
    names = ["narrowband radio SNR >= 1 at Proxima distance",
             "1 MHz radio SNR >= 1 at Proxima distance",
             "narrowband radio SNR >= 1 at 26000 ly",
             "optical >= 1 photon/s at 26000 ly",
             "optical >= 1e6 photon/s at 1000 ly",
             "real-time control round trip under 60 s at 1000 ly"]
    rows = NamedTuple[]
    for p in levels
        pt = p * a.wallplug_efficiency
        passes = [radio_snr(a, pt, d_prox, a.narrow_bw_hz) >= 1,
                  radio_snr(a, pt, d_prox, a.broad_bw_hz) >= 1,
                  radio_snr(a, pt, d_gc, a.narrow_bw_hz) >= 1,
                  optical_rate(a, pt, d_gc) >= 1,
                  optical_rate(a, pt, d_1000) >= 1.0e6,
                  2 * d_1000 / C <= 60]
        push!(rows, (electric_power_w = p, tx_power_w = pt,
                     collection_area_m2 = required_collection_area_m2(a, p),
                     criteria = names, passes = passes))
    end
    return rows
end

function flipped_conclusions(rows)
    isempty(rows) && return String[]
    names = rows[1].criteria
    flips = String[]
    for (i, n) in enumerate(names)
        vals = [r.passes[i] for r in rows]
        any(vals) && !all(vals) && push!(flips, n)
    end
    return flips
end

# ---------------------------------------------------------------
# Checks and report
# ---------------------------------------------------------------

near(a, b, rel) = abs(a - b) <= rel * abs(b)

function run_checks()
    out = Tuple{String,Bool}[]
    spec = CarrierSpec(name = "Illustrative 1.42 GHz", carrier_hz = 1.42e9, los_accel_m_s2 = 0.034,
                       scint_timescale_s = 1000.0, dispersion_measure = 0.04,
                       rx_power_w = 4.97e-17, noise_temp_k = 20.0)
    fd = doppler_drift_rate(spec)
    push!(out, ("drift rate near 0.161 Hz/s", near(fd, 0.161, 0.01)))
    push!(out, ("optimal coherent time near 2.49 s", near(optimal_coherent_time(fd), 2.49, 0.01)))
    push!(out, ("fade margin at 1 percent near 19.98 dB", near(fade_margin_db(0.01), 19.98, 0.001)))
    push!(out, ("dispersion smear small at 1 MHz", dispersion_smear_s(0.04, 1.0e6, 1.42e9) < 1.0e-6))
    push!(out, ("effective bandwidth never below drift-optimal floor",
          effective_bandwidth_hz(spec, 2.49) >= sqrt(2 * fd) * 0.99))
    push!(out, ("required counts at z=5, B=0 equal 25", near(required_signal_counts(5, 0), 25.0, 1e-9)))
    push!(out, ("required counts at z=5, B=100 near 64.04", near(required_signal_counts(5, 100), 64.04, 0.001)))
    push!(out, ("threshold at nb=0.01, alpha=1e-6 is 3", threshold_for_false_alarm(0.01, 1.0e-6) == 3))
    push!(out, ("threshold at nb=0.01, alpha=1e-12 is 5", threshold_for_false_alarm(0.01, 1.0e-12) == 5))
    k = threshold_for_false_alarm(0.01, 1.0e-15)
    push!(out, ("threshold at alpha=1e-15 is 7", k == 7))
    push!(out, ("pulse photons for Pd 0.9 near 10.52", near(required_pulse_photons(0.01, k, 0.9), 10.52, 0.005)))
    sim = simulate_detection(10.52, 0.01, k, 200_000)
    push!(out, ("simulated detection near 0.9", abs(sim.detection_rate - 0.9) < 0.005))
    a = EnvelopeAssumptions()
    push!(out, ("narrowband SNR at Proxima and 10 MW near 1.8e5", near(radio_snr(a, 1.0e7, 4.0e16, 1.0), 1.8e5, 0.01)))
    push!(out, ("1 GW needs near 2e7 m2 of 20 percent solar at 250 W/m2",
          near(required_collection_area_m2(a, 1.0e9), 2.0e7, 1e-9)))
    flips = flipped_conclusions(envelope_table(a))
    push!(out, ("real-time control never flips with power",
          !("real-time control round trip under 60 s at 1000 ly" in flips)))
    push!(out, ("1 MHz Proxima criterion flips between 10 MW and 100 MW",
          "1 MHz radio SNR >= 1 at Proxima distance" in flips))
    return out
end

fmt(x) = @sprintf("%.4g", x)

function report_all()
    io = IOBuffer()
    spec = CarrierSpec(name = "Illustrative 1.42 GHz", carrier_hz = 1.42e9, los_accel_m_s2 = 0.034,
                       scint_timescale_s = 1000.0, dispersion_measure = 0.04,
                       rx_power_w = 4.97e-17, noise_temp_k = 20.0)
    fd = doppler_drift_rate(spec)
    println(io, "CARRIER (all inputs illustrative; replace with measured values)")
    println(io, "drift ", fmt(fd), " Hz/s; coherent limit ", fmt(optimal_coherent_time(fd)), " s")
    for t in (0.1, 1.0, 2.49, 10.0, 100.0)
        println(io, "t=", fmt(t), " s  B_eff=", fmt(effective_bandwidth_hz(spec, t)),
                " Hz  snr=", fmt(snr_effective_bandwidth(spec, t)))
    end
    println(io, "drift-limited snr over 1 h: ", fmt(drift_limited_snr(spec, 3600.0)))
    println(io, "fade margin for 1 percent outage: ", fmt(fade_margin_db(0.01)), " dB")
    println(io, "max modulation bandwidth for dispersion at DM 0.04: ", fmt(max_modulation_bw_hz(0.04, 1.42e9)), " Hz")

    ground = SiteSpec(name = "ground", in_space = false, zenith_transmission = 0.85, elevation_deg = 45.0,
                      fried_r0_m = 0.2, adaptive_optics_residual = 0.2, sky_radiance_w_m2_sr_m = 1.0e3,
                      filter_bw_m = 1.0e-9, fov_sr = 1.0e-12)
    relay = SiteSpec(name = "relay", in_space = true, sky_radiance_w_m2_sr_m = 1.0e2,
                     filter_bw_m = 1.0e-9, fov_sr = 1.0e-12)
    cmp = compare_sites(ground, relay; tx_power_w = 1.0e6, aperture_m = 10.0, efficiency = 1.0,
                        wavelength_m = 1.0e-6, rx_area_m2 = pi * 25.0, z = 5.0, integration_s = 1.0)
    println(io, "SITING (site numbers are placeholders, not measured data)")
    println(io, "ground max distance ", fmt(cmp.ground.max_distance_m / LY), " ly; relay ",
            fmt(cmp.relay.max_distance_m / LY), " ly; ratio ", fmt(cmp.distance_ratio_relay_over_ground))

    println(io, "BEACON")
    d = beacon_design(avg_photon_rate = 5.0, nb_per_slot = 0.01, slot_s = 1.0e-9, period_s = 3.0,
                      search_trials = 1.0e6, total_false_alarm = 1.0e-9, target_pd = 0.9)
    println(io, "threshold ", d.threshold, "  pulse photons available ", fmt(d.ns_available),
            "  needed ", fmt(d.ns_needed), "  Pd at available ", fmt(d.pd_at_available),
            "  duty cycle ", fmt(d.duty_cycle))

    a = EnvelopeAssumptions()
    println(io, "ENVELOPE (wall-plug efficiency ", fmt(a.wallplug_efficiency), " is an upper bound)")
    rows = envelope_table(a)
    for r in rows
        println(io, "P=", fmt(r.electric_power_w), " W  collection area=", fmt(r.collection_area_m2), " m2")
        for (n, p) in zip(r.criteria, r.passes)
            println(io, "   ", p ? "meets " : "fails ", n)
        end
    end
    println(io, "conclusions that change across levels: ", join(flipped_conclusions(rows), "; "))
    println(io, "minimum power, narrowband SNR 1 at 26000 ly: ",
            fmt(min_radio_power_w(a, 1.0, 26000 * LY, 1.0)), " W")
    println(io, "minimum power, 1 photon/s optical at 26000 ly: ",
            fmt(min_optical_power_w(a, 1.0, 26000 * LY)), " W")
    return String(take!(io))
end

end # module

if abspath(PROGRAM_FILE) == @__FILE__
    using .CarrierSitingBeaconEnvelope
    failures = [n for (n, ok) in run_checks() if !ok]
    println(report_all())
    println(isempty(failures) ? "all checks passed" : "failed: " * join(failures, "; "))
end
