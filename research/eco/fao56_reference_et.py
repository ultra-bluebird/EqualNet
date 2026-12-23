# SPDX-License-Identifier: MIT OR Apache-2.0
"""FAO-56 reference evapotranspiration: daily and hourly Penman-Monteith, Hargreaves, and conformance vectors.

Pure functions with explicit units (kPa, degC, MJ m-2 per period, m/s). Published worked examples are
used as test vectors. Tier A: arithmetic conformance only; no claim about any site. Standard library only.
"""
import math, unittest

GSC = 0.0820
SIGMA_DAY = 4.903e-9
SIGMA_HOUR = 4.903e-9 / 24.0
LAMBDA_MJ_PER_MM = 1.0 / 0.408


def e0(t):
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def slope(t):
    return 4098.0 * e0(t) / (t + 237.3) ** 2


def pressure(z):
    return 101.3 * ((293.0 - 0.0065 * z) / 293.0) ** 5.26


def gamma(p):
    return 0.000665 * p


def es_daily(tmax, tmin):
    return (e0(tmax) + e0(tmin)) / 2.0


def ea_from_rh(tmax, tmin, rhmax, rhmin):
    return (e0(tmin) * rhmax / 100.0 + e0(tmax) * rhmin / 100.0) / 2.0


def wind_2m(uz, z):
    return uz * 4.87 / math.log(67.8 * z - 5.42)


def _decl(doy):
    return 0.409 * math.sin(2 * math.pi * doy / 365.0 - 1.39)


def _dr(doy):
    return 1.0 + 0.033 * math.cos(2 * math.pi * doy / 365.0)


def sunset_angle(lat_deg, doy):
    phi, d = math.radians(lat_deg), _decl(doy)
    return math.acos(max(-1.0, min(1.0, -math.tan(phi) * math.tan(d))))


def ra_daily(lat_deg, doy):
    phi, d, ws = math.radians(lat_deg), _decl(doy), sunset_angle(lat_deg, doy)
    return 24.0 * 60.0 / math.pi * GSC * _dr(doy) * (ws * math.sin(phi) * math.sin(d) + math.cos(phi) * math.cos(d) * math.sin(ws))


def daylight_hours(lat_deg, doy):
    return 24.0 / math.pi * sunset_angle(lat_deg, doy)


def ra_hourly(lat_deg, doy, t_mid, lz, lm, t1=1.0):
    phi, d = math.radians(lat_deg), _decl(doy)
    b = 2 * math.pi * (doy - 81) / 364.0
    sc = 0.1645 * math.sin(2 * b) - 0.1255 * math.cos(b) - 0.025 * math.sin(b)
    w = math.pi / 12.0 * ((t_mid + 0.06667 * (lz - lm) + sc) - 12.0)
    w1, w2 = w - math.pi * t1 / 24.0, w + math.pi * t1 / 24.0
    return 12.0 * 60.0 / math.pi * GSC * _dr(doy) * ((w2 - w1) * math.sin(phi) * math.sin(d) +
                                                       math.cos(phi) * math.cos(d) * (math.sin(w2) - math.sin(w1)))


def eto_daily(tmax, tmin, u2, z, lat_deg, doy, ea=None, rhmax=None, rhmin=None, rs=None, n_sun=None,
              t_month=None, t_prev_month=None, es_mode="mean_of_extremes"):
    if ea is None:
        if rhmax is None or rhmin is None:
            raise ValueError("need ea or rhmax and rhmin")
        ea = ea_from_rh(tmax, tmin, rhmax, rhmin)
    tmean = (tmax + tmin) / 2.0
    p = pressure(z)
    g, dl = gamma(p), slope(tmean)
    es = es_daily(tmax, tmin) if es_mode == "mean_of_extremes" else e0(tmean)
    ra, nn = ra_daily(lat_deg, doy), daylight_hours(lat_deg, doy)
    if rs is None:
        if n_sun is None:
            raise ValueError("need rs or n_sun")
        rs = (0.25 + 0.50 * n_sun / nn) * ra
    rso = (0.75 + 2e-5 * z) * ra
    rns = 0.77 * rs
    tk = ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2.0
    rnl = SIGMA_DAY * tk * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * min(rs / rso, 1.0) - 0.35)
    rn = rns - rnl
    gflux = 0.14 * (t_month - t_prev_month) if t_month is not None and t_prev_month is not None else 0.0
    den = dl + g * (1.0 + 0.34 * u2)
    rad_term = 0.408 * (rn - gflux) * dl / den
    aero_term = 900.0 / (tmean + 273.0) * u2 * (es - ea) * g / den
    return {"eto": rad_term + aero_term, "radiation_term": rad_term, "aerodynamic_term": aero_term, "rn": rn, "ra": ra, "rs": rs,
            "es": es, "ea": ea, "delta": dl, "gamma": g, "daylight_h": nn, "g_flux": gflux}


def eto_hourly(t, rh, u2, z, lat_deg, doy, t_mid, lz, lm, rs=None, rs_over_rso_night=0.8):
    p = pressure(z)
    g, dl = gamma(p), slope(t)
    es = e0(t)
    ea = es * rh / 100.0
    ra = ra_hourly(lat_deg, doy, t_mid, lz, lm)
    rso = (0.75 + 2e-5 * z) * ra
    rns = 0.77 * (rs if rs is not None else 0.0)
    ratio = (rs / rso) if (rs is not None and rso > 0) else rs_over_rso_night
    rnl = SIGMA_HOUR * (t + 273.16) ** 4 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * ratio - 0.35)
    rn = rns - rnl
    gflux = (0.1 if rn > 0 else 0.5) * rn
    den = dl + g * (1.0 + 0.34 * u2)
    eto = (0.408 * (rn - gflux) * dl + g * 37.0 / (t + 273.0) * u2 * (es - ea)) / den
    return {"eto": eto, "rn": rn, "ra": ra, "es": es, "ea": ea, "g_flux": gflux}


def hargreaves(tmax, tmin, ra_mj, convert=True):
    """FAO-56 Eq. 52 needs Ra in mm/day equivalent evaporation, i.e. 0.408 times the MJ value."""
    if tmax < tmin:
        raise ValueError("tmax below tmin")
    ra = 0.408 * ra_mj if convert else ra_mj
    return 0.0023 * ((tmax + tmin) / 2.0 + 17.8) * math.sqrt(tmax - tmin) * ra


class Tests(unittest.TestCase):
    def test_bangkok_example_matches_published_intermediates_and_result(self):
        r = eto_daily(34.8, 25.6, 2.0, 2, 13.73, 105, ea=2.85, n_sun=8.5, t_month=30.2, t_prev_month=29.2)
        self.assertAlmostEqual(r["delta"], 0.246, places=3)
        self.assertAlmostEqual(r["gamma"], 0.0674, delta=0.0002)
        self.assertAlmostEqual(r["es"], 4.42, places=2)
        self.assertAlmostEqual(r["ra"], 38.06, delta=0.05)
        self.assertAlmostEqual(r["rn"], 14.33, delta=0.05)
        self.assertAlmostEqual(r["radiation_term"], 3.97, delta=0.03)
        self.assertAlmostEqual(r["aerodynamic_term"], 1.75, delta=0.03)
        self.assertAlmostEqual(r["eto"], 5.72, delta=0.04)

    def test_uccle_example_with_humidity_and_converted_wind(self):
        u2 = wind_2m(10.0 / 3.6, 10.0)
        self.assertAlmostEqual(u2, 2.078, delta=0.01)
        r = eto_daily(21.5, 12.3, u2, 100, 50.80, 187, rhmax=84, rhmin=63, n_sun=9.25)
        self.assertAlmostEqual(r["ea"], 1.409, places=2)
        self.assertAlmostEqual(r["ra"], 41.09, delta=0.1)
        self.assertAlmostEqual(r["eto"], 3.88, delta=0.1)

    def test_ndiaye_hourly_example_day_and_night(self):
        day = eto_hourly(38, 52, 3.3, 8, 16.22, 274, 14.5, 15.0, 16.25, rs=2.450)
        self.assertAlmostEqual(day["ra"], 3.543, delta=0.02)
        self.assertAlmostEqual(day["rn"], 1.749, delta=0.02)
        self.assertAlmostEqual(day["eto"], 0.63, delta=0.02)
        night = eto_hourly(28, 90, 1.9, 8, 16.22, 274, 2.5, 15.0, 16.25, rs=None)
        self.assertAlmostEqual(night["rn"], -0.100, delta=0.01)
        self.assertAlmostEqual(night["g_flux"], -0.050, delta=0.01)
        self.assertAlmostEqual(night["eto"], 0.0, delta=0.01)

    def test_hargreaves_without_conversion_overestimates_by_one_over_0p408(self):
        ra = ra_daily(33.45, 180)
        right, wrong = hargreaves(41.0, 26.0, ra), hargreaves(41.0, 26.0, ra, convert=False)
        self.assertAlmostEqual(wrong / right, 1.0 / 0.408, places=9)
        self.assertAlmostEqual(wrong / right, 2.4510, places=3)
        self.assertGreater(wrong, 15.0)

    def test_es_from_extremes_exceeds_es_at_mean_temperature(self):
        a = eto_daily(34.8, 25.6, 2.0, 2, 13.73, 105, ea=2.85, n_sun=8.5, es_mode="mean_of_extremes")
        b = eto_daily(34.8, 25.6, 2.0, 2, 13.73, 105, ea=2.85, n_sun=8.5, es_mode="at_mean_temperature")
        self.assertGreater(a["es"], b["es"])
        self.assertGreater(a["eto"], b["eto"])
        self.assertAlmostEqual(a["es"] - b["es"], 4.42 - e0(30.2), places=2)

    def test_input_validation(self):
        with self.assertRaises(ValueError):
            eto_daily(30, 20, 2.0, 0, 33, 100)
        with self.assertRaises(ValueError):
            hargreaves(10, 20, 30)


if __name__ == "__main__":
    unittest.main()
