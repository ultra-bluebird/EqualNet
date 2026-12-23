# SPDX-License-Identifier: MIT OR Apache-2.0
# Detection versus capacity, energy-per-bit threshold specification,
# optical bits per photon with background, and pointing / point-ahead budget.
# Labels: [established] standard formula, [assumption], [design] proposal.

module DetectionCapacityEnergy

using Printf

export RadioLink, ThresholdSpec, THRESHOLD_FIELDS,
       radio_rx_power, noise_power, link_snr, shannon_capacity, gap_capacity,
       power_limited_capacity, radiometer_snr, noise_wall_snr, bandwidth_sweep,
       energy_report, minimum_tx_energy_per_bit,
       optical_gain, optical_photon_rate, photon_energy, background_photons_per_slot,
       poisson_pmf, ppm_symbol_error, required_signal_photons, ppm_link,
       beam_half_angle, pointing_loss_bias, pointing_loss_jitter,
       max_offset_for_loss_db, point_ahead_angle, max_proper_motion_error,
       combine_quadrature, mas_per_year_to_rad_per_s, rad_per_s_to_mas_per_year,
       run_checks, report_all

const SPEED_OF_LIGHT = 299792458.0
const PLANCK = 6.62607015e-34
const BOLTZMANN = 1.380649e-23
const LIGHT_YEAR = 9.4607304725808e15
const SECONDS_PER_YEAR = 31557600.0
const MAS_TO_RAD = 4.84813681109536e-9

function require_positive(name::AbstractString, value::Real)
    if !(isfinite(value) && value > 0)
        throw(ArgumentError("$name must be finite and greater than zero, got $value"))
    end
    return Float64(value)
end

function require_nonnegative(name::AbstractString, value::Real)
    if !(isfinite(value) && value >= 0)
        throw(ArgumentError("$name must be finite and not negative, got $value"))
    end
    return Float64(value)
end

# ---------------------------------------------------------------
# Detection versus capacity (radio)
# ---------------------------------------------------------------

struct RadioLink
    name::String
    distance_m::Float64
    wavelength_m::Float64
    tx_power_w::Float64
    tx_gain::Float64
    rx_area_m2::Float64
    noise_temp_k::Float64
end

function RadioLink(name, distance_m, wavelength_m, tx_power_w, tx_gain, rx_area_m2, noise_temp_k)
    return RadioLink(String(name),
        require_positive("distance_m", distance_m),
        require_positive("wavelength_m", wavelength_m),
        require_positive("tx_power_w", tx_power_w),
        require_positive("tx_gain", tx_gain),
        require_positive("rx_area_m2", rx_area_m2),
        require_positive("noise_temp_k", noise_temp_k))
end

radio_rx_power(l::RadioLink) =
    l.tx_power_w * l.tx_gain / (4pi * l.distance_m^2) * l.rx_area_m2

noise_power(temp_k::Real, bandwidth_hz::Real) =
    BOLTZMANN * require_positive("temp_k", temp_k) * require_positive("bandwidth_hz", bandwidth_hz)

link_snr(l::RadioLink, bandwidth_hz::Real) =
    radio_rx_power(l) / noise_power(l.noise_temp_k, bandwidth_hz)

shannon_capacity(bandwidth_hz::Real, snr::Real) =
    require_positive("bandwidth_hz", bandwidth_hz) * log2(1 + require_nonnegative("snr", snr))

# Coding gap in dB between a practical code and the Shannon bound.
# The value is an input. No default gap is claimed here.
function gap_capacity(bandwidth_hz::Real, snr::Real, gap_db::Real)
    require_nonnegative("gap_db", gap_db)
    return shannon_capacity(bandwidth_hz, snr / 10.0^(gap_db / 10))
end

power_limited_capacity(rx_power_w::Real, temp_k::Real) =
    require_positive("rx_power_w", rx_power_w) /
    (BOLTZMANN * require_positive("temp_k", temp_k) * log(2))

# Energy detection of a wideband signal with known noise power (approximation, small SNR).
radiometer_snr(snr_in::Real, bandwidth_hz::Real, integration_s::Real) =
    snr_in * sqrt(require_positive("bandwidth_hz", bandwidth_hz) *
                  require_positive("integration_s", integration_s))

# Noise-uncertainty wall: energy detection fails below this input SNR no matter
# how long it integrates. From the cognitive-radio literature; verify against a primary source.
function noise_wall_snr(uncertainty_db::Real)
    rho = 10.0^(require_nonnegative("uncertainty_db", uncertainty_db) / 10)
    return (rho^2 - 1) / rho
end

function bandwidth_sweep(l::RadioLink; bandwidths = 10.0 .^ range(0, 9, length = 10),
                         gap_db::Real = 0.0, integration_s::Real = 1.0)
    pr = radio_rx_power(l)
    limit = power_limited_capacity(pr, l.noise_temp_k)
    rows = NamedTuple[]
    for b in bandwidths
        snr = link_snr(l, b)
        cap = shannon_capacity(b, snr)
        push!(rows, (bandwidth_hz = b,
                     noise_w = noise_power(l.noise_temp_k, b),
                     snr = snr,
                     capacity_bps = cap,
                     capacity_with_gap_bps = gap_capacity(b, snr, gap_db),
                     fraction_of_power_limit = cap / limit,
                     energy_detection_snr = radiometer_snr(snr, b, integration_s)))
    end
    return rows
end

# ---------------------------------------------------------------
# Energy-per-bit threshold specification
# ---------------------------------------------------------------

const THRESHOLD_FIELDS = (:name, :channel, :distance_m, :wavelength_m, :tx_power_w,
    :tx_gain, :tx_aperture_m, :rx_area_m2, :integration_s, :noise_temp_k,
    :bandwidth_hz, :background_w, :target_error_rate)

Base.@kwdef struct ThresholdSpec
    name::String
    channel::Symbol
    distance_m::Float64
    wavelength_m::Float64
    tx_power_w::Float64
    tx_gain::Float64 = 0.0
    tx_aperture_m::Float64 = 0.0
    rx_area_m2::Float64
    integration_s::Float64
    noise_temp_k::Float64 = 0.0
    bandwidth_hz::Float64 = 0.0
    background_w::Float64 = 0.0
    target_error_rate::Float64
end

function validate(s::ThresholdSpec)
    s.channel in (:radio, :optical) || throw(ArgumentError("channel must be :radio or :optical"))
    require_positive("distance_m", s.distance_m)
    require_positive("wavelength_m", s.wavelength_m)
    require_positive("tx_power_w", s.tx_power_w)
    require_positive("rx_area_m2", s.rx_area_m2)
    require_positive("integration_s", s.integration_s)
    require_nonnegative("background_w", s.background_w)
    if !(0 < s.target_error_rate < 1)
        throw(ArgumentError("target_error_rate must be between 0 and 1 exclusive"))
    end
    if s.channel == :radio
        require_positive("tx_gain", s.tx_gain)
        require_positive("noise_temp_k", s.noise_temp_k)
        require_positive("bandwidth_hz", s.bandwidth_hz)
    else
        require_positive("tx_aperture_m", s.tx_aperture_m)
    end
    return true
end

# Transmit-side energy per delivered bit is a ratio of two inputs. Receiver-side
# energy per bit is compared with kT ln2 only for radio; no optical floor is asserted.
function energy_report(s::ThresholdSpec, rx_power_w::Real, delivered_bps::Real)
    validate(s)
    require_positive("rx_power_w", rx_power_w)
    require_positive("delivered_bps", delivered_bps)
    eb_tx = s.tx_power_w / delivered_bps
    eb_rx = rx_power_w / delivered_bps
    floor_j = s.channel == :radio ? BOLTZMANN * s.noise_temp_k * log(2) : NaN
    margin_db = s.channel == :radio ? 10 * log10(eb_rx / floor_j) : NaN
    return (name = s.name, channel = s.channel, delivered_bps = delivered_bps,
            bits_in_integration = delivered_bps * s.integration_s,
            tx_energy_per_bit_j = eb_tx, rx_energy_per_bit_j = eb_rx,
            floor_j = floor_j, margin_db = margin_db,
            target_error_rate = s.target_error_rate)
end

# Smallest transmit energy per bit at the Shannon power limit: kT ln2 * Pt / Pr.
minimum_tx_energy_per_bit(l::RadioLink) =
    BOLTZMANN * l.noise_temp_k * log(2) * l.tx_power_w / radio_rx_power(l)

# ---------------------------------------------------------------
# Optical bits per photon with background (pulse-position modulation)
# ---------------------------------------------------------------

photon_energy(wavelength_m::Real) = PLANCK * SPEED_OF_LIGHT / require_positive("wavelength_m", wavelength_m)

# Gain = efficiency * (pi D / lambda)^2 (assumption: aperture efficiency enters as a single factor).
function optical_gain(aperture_m::Real, wavelength_m::Real, efficiency::Real)
    if !(0 < efficiency <= 1)
        throw(ArgumentError("efficiency must be in (0, 1]"))
    end
    x = pi * require_positive("aperture_m", aperture_m) / require_positive("wavelength_m", wavelength_m)
    return efficiency * x^2
end

function optical_photon_rate(tx_power_w, aperture_m, efficiency, wavelength_m, distance_m, rx_area_m2)
    g = optical_gain(aperture_m, wavelength_m, efficiency)
    flux = require_positive("tx_power_w", tx_power_w) * g /
           (4pi * require_positive("distance_m", distance_m)^2)
    return flux * require_positive("rx_area_m2", rx_area_m2) / photon_energy(wavelength_m)
end

background_photons_per_slot(background_w::Real, wavelength_m::Real, slot_s::Real) =
    require_nonnegative("background_w", background_w) / photon_energy(wavelength_m) *
    require_positive("slot_s", slot_s)

function poisson_pmf(mean::Real, kmax::Int)
    require_nonnegative("mean", mean)
    kmax >= 1 || throw(ArgumentError("kmax must be at least 1"))
    pmf = Vector{Float64}(undef, kmax + 1)
    pmf[1] = exp(-mean)
    for k in 1:kmax
        pmf[k + 1] = pmf[k] * mean / k
    end
    return pmf
end

# Symbol error of M-ary pulse-position modulation with a photon-counting receiver.
# The signal slot has mean ns + nb; each other slot has mean nb. The receiver picks the
# slot with the largest count and breaks ties uniformly. Closed form uses
# sum_j C(n,j) q^j r^(n-j) / (j+1) = ((q+r)^(n+1) - r^(n+1)) / ((n+1) q).
function ppm_symbol_error(ns::Real, nb::Real, m::Integer)
    require_nonnegative("ns", ns)
    require_nonnegative("nb", nb)
    m >= 2 || throw(ArgumentError("m must be at least 2"))
    mean_s = ns + nb
    mean_s <= 500 || throw(ArgumentError("mean count above 500 is outside the supported range"))
    kmax = ceil(Int, mean_s + 12 * sqrt(mean_s) + 30)
    ps = poisson_pmf(mean_s, kmax)
    pb = poisson_pmf(nb, kmax)
    p_correct = 0.0
    r = 0.0
    for idx in 1:(kmax + 1)
        q = pb[idx]
        weight = if r <= 0.0
            q <= 0.0 ? 0.0 : q^(m - 1) / m
        elseif q <= 0.0
            r^(m - 1)
        else
            r^m * expm1(m * log1p(q / r)) / (m * q)
        end
        p_correct += ps[idx] * weight
        r += q
    end
    return clamp(1.0 - p_correct, 0.0, 1.0)
end

function required_signal_photons(target_ser::Real, nb::Real, m::Integer; ns_max::Real = 400.0)
    0 < target_ser < 1 || throw(ArgumentError("target_ser must be in (0, 1)"))
    lo = 1.0e-3
    hi = Float64(ns_max)
    if ppm_symbol_error(hi, nb, m) > target_ser
        throw(DomainError(target_ser, "target not reachable below ns_max at this background"))
    end
    if ppm_symbol_error(lo, nb, m) <= target_ser
        return lo
    end
    for _ in 1:80
        mid = sqrt(lo * hi)
        if ppm_symbol_error(mid, nb, m) > target_ser
            lo = mid
        else
            hi = mid
        end
    end
    return hi
end

# Average received photon rate is spread over one pulse per M slots.
# Net bits per symbol are log2(M) * (1 - SER) [assumption: uncoded, errored symbols are lost].
function ppm_link(photon_rate::Real, m::Integer, slot_s::Real, background_w::Real, wavelength_m::Real)
    require_positive("photon_rate", photon_rate)
    require_positive("slot_s", slot_s)
    nb = background_photons_per_slot(background_w, wavelength_m, slot_s)
    ns = photon_rate * m * slot_s
    ser = ppm_symbol_error(ns, nb, m)
    bits_per_symbol = log2(m) * (1 - ser)
    return (m = m, slot_s = slot_s, ns_per_pulse = ns, nb_per_slot = nb,
            symbol_error = ser, bits_per_s = bits_per_symbol / (m * slot_s),
            net_bits_per_signal_photon = bits_per_symbol / ns)
end

# ---------------------------------------------------------------
# Pointing and point-ahead budget
# ---------------------------------------------------------------

mas_per_year_to_rad_per_s(mu::Real) = mu * MAS_TO_RAD / SECONDS_PER_YEAR
rad_per_s_to_mas_per_year(w::Real) = w * SECONDS_PER_YEAR / MAS_TO_RAD

# 1/e^2 intensity half-angle of a Gaussian beam with waist radius D/2 (aperture truncation ignored).
beam_half_angle(wavelength_m::Real, aperture_m::Real) =
    2 * require_positive("wavelength_m", wavelength_m) / (pi * require_positive("aperture_m", aperture_m))

pointing_loss_bias(offset_rad::Real, theta0_rad::Real) =
    exp(-2 * require_nonnegative("offset_rad", offset_rad)^2 / require_positive("theta0_rad", theta0_rad)^2)

# Expected fractional power for a fixed bias plus per-axis Gaussian jitter.
function pointing_loss_jitter(bias_rad::Real, sigma_rad::Real, theta0_rad::Real)
    require_nonnegative("bias_rad", bias_rad)
    require_nonnegative("sigma_rad", sigma_rad)
    require_positive("theta0_rad", theta0_rad)
    return exp(-2 * bias_rad^2 / (theta0_rad^2 + 4 * sigma_rad^2)) /
           (1 + 4 * sigma_rad^2 / theta0_rad^2)
end

max_offset_for_loss_db(loss_db::Real, theta0_rad::Real) =
    require_positive("theta0_rad", theta0_rad) *
    sqrt(log(10.0^(require_positive("loss_db", loss_db) / 10)) / 2)

# Angular shift of a receiver with transverse angular velocity mu during the light travel time.
point_ahead_angle(mu_rad_per_s::Real, distance_m::Real) =
    abs(mu_rad_per_s) * require_positive("distance_m", distance_m) / SPEED_OF_LIGHT

# Largest proper-motion knowledge error that keeps the aim error within offset_rad.
max_proper_motion_error(offset_rad::Real, distance_m::Real) =
    require_positive("offset_rad", offset_rad) /
    (require_positive("distance_m", distance_m) / SPEED_OF_LIGHT)

# Independent error terms combined in quadrature [assumption: independence].
combine_quadrature(terms::AbstractVector{<:Real}) =
    sqrt(sum(require_nonnegative("term", t)^2 for t in terms))

# ---------------------------------------------------------------
# Checks and report
# ---------------------------------------------------------------

function near(a, b, rel)
    return abs(a - b) <= rel * abs(b)
end

function run_checks()
    results = Tuple{String,Bool}[]
    link = RadioLink("Proxima radio", 4.0e16, 0.21, 1.0e7, 1.0e7, 1.0e4, 20.0)
    pr = radio_rx_power(link)
    push!(results, ("rx power near 5e-17 W", near(pr, 4.97e-17, 0.02)))
    push!(results, ("noise at 1 Hz near 2.76e-22 W", near(noise_power(20.0, 1.0), 2.76e-22, 0.01)))
    push!(results, ("snr at 1 MHz near 0.18", near(link_snr(link, 1.0e6), 0.18, 0.02)))
    push!(results, ("capacity at 1 MHz near 2.39e5 bit/s",
          near(shannon_capacity(1.0e6, link_snr(link, 1.0e6)), 2.39e5, 0.01)))
    push!(results, ("power-limited ceiling near 2.60e5 bit/s",
          near(power_limited_capacity(pr, 20.0), 2.60e5, 0.01)))
    push!(results, ("minimum tx energy per bit near 38.5 J",
          near(minimum_tx_energy_per_bit(link), 38.5, 0.01)))
    push!(results, ("capacity grows with bandwidth and stays under the ceiling",
          all(diff([r.capacity_bps for r in bandwidth_sweep(link)]) .> 0) &&
          all(r.fraction_of_power_limit < 1 for r in bandwidth_sweep(link))))
    push!(results, ("ppm error with no signal equals (M-1)/M", near(ppm_symbol_error(0.0, 0.5, 16), 15 / 16, 1e-9)))
    push!(results, ("ppm error with no background matches closed form",
          near(ppm_symbol_error(5.0, 0.0, 16), exp(-5.0) * 15 / 16, 1e-6)))
    push!(results, ("ppm error falls as signal rises",
          ppm_symbol_error(2.0, 0.3, 16) > ppm_symbol_error(6.0, 0.3, 16)))
    push!(results, ("beam half angle near 6.37e-8 rad", near(beam_half_angle(1.0e-6, 10.0), 6.37e-8, 0.01)))
    push!(results, ("pointing loss is 1 at zero offset", pointing_loss_bias(0.0, 6.37e-8) == 1.0))
    push!(results, ("jitter loss equals bias loss when jitter is zero",
          near(pointing_loss_jitter(2.0e-8, 0.0, 6.37e-8), pointing_loss_bias(2.0e-8, 6.37e-8), 1e-12)))
    return results
end

function fmt(x)
    return @sprintf("%.4g", x)
end

function report_all()
    io = IOBuffer()
    link = RadioLink("Proxima radio", 4.0e16, 0.21, 1.0e7, 1.0e7, 1.0e4, 20.0)
    println(io, "RADIO: detection versus capacity (gap input 0 dB, 1 s integration)")
    for r in bandwidth_sweep(link)
        println(io, "B=", fmt(r.bandwidth_hz), " Hz  snr=", fmt(r.snr), "  capacity=", fmt(r.capacity_bps),
                " bit/s  fraction of ceiling=", fmt(r.fraction_of_power_limit),
                "  energy-detection snr=", fmt(r.energy_detection_snr))
    end
    println(io, "noise wall at 1 dB uncertainty: snr ", fmt(noise_wall_snr(1.0)))
    println(io, "minimum tx energy per bit: ", fmt(minimum_tx_energy_per_bit(link)), " J")

    rate = optical_photon_rate(1.0e6, 10.0, 1.0, 1.0e-6, 4.0e16, pi * 25.0)
    println(io, "OPTICAL: photon rate at Proxima: ", fmt(rate), " per s (ideal pointing, efficiency 1)")
    for m in (4, 16, 64, 256)
        for bg in (0.0, 1.0e-13)
            l = ppm_link(rate, m, 1.0e-9, bg, 1.0e-6)
            println(io, "M=", m, " bg=", fmt(bg), " W  ns=", fmt(l.ns_per_pulse), " nb=", fmt(l.nb_per_slot),
                    " SER=", fmt(l.symbol_error), " rate=", fmt(l.bits_per_s),
                    " bit/s  bits/photon=", fmt(l.net_bits_per_signal_photon))
        end
    end

    theta0 = beam_half_angle(1.0e-6, 10.0)
    dist = 4.0e16
    mu = mas_per_year_to_rad_per_s(3850.0)  # illustrative input; replace with catalog value
    println(io, "POINTING: theta0=", fmt(theta0), " rad; 1 dB offset limit=", fmt(max_offset_for_loss_db(1.0, theta0)), " rad")
    println(io, "point-ahead for illustrative proper motion: ", fmt(point_ahead_angle(mu, dist)), " rad")
    println(io, "proper-motion error allowed for 0.2*theta0 aim error: ",
            fmt(rad_per_s_to_mas_per_year(max_proper_motion_error(0.2 * theta0, dist))), " mas/yr")
    return String(take!(io))
end

end # module

if abspath(PROGRAM_FILE) == @__FILE__
    using .DetectionCapacityEnergy
    failures = [name for (name, ok) in run_checks() if !ok]
    println(report_all())
    println(isempty(failures) ? "all checks passed" : "failed: " * join(failures, "; "))
end
