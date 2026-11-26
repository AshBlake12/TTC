"""
================================================================================
cubesat_propagator.py
================================================================================
3U CubeSat Orbit Propagator & 433 MHz LoRa SF11 Uplink Budget Analyser

Propagates FIVE circular 450 km orbital initial conditions over the Pilani
ground station and computes:
  - Detailed 433 MHz LoRa SF11 uplink link budget (10 deg baseline)
  - Elevation sweep (5 to 90 deg across LoRa SF7 - SF12)
  - 433 MHz terrestrial RFI noise-temperature sensitivity (290 K to 10,000 K)
  - 7-day pass predictions over Pilani with per-pass SF11 uplink margins,
    peak |Doppler|, and peak Doppler drift rate (Hz/s)

Hardware / RF chain (Ground Station -> 3U CubeSat Uplink):
  TX SDR    : HackRF One (gr-lora_sdr, BW = 125 kHz, SF11, LDRO enabled)
  HPA       : Mini-Circuits ZHL-20W-13+ (+41.0 dBm @ P1dB, 50 dB gain)
  GS Ant    : Modified 5-element Tejtronics Yagi (8.0 dBi, VSWR 1.3, linear)
  Rotator   : SatNOGS Rotator v3 (+/- 1.0 deg pointing accuracy)
  GS Feed   : 10.0 m RG-58 coax + SPDT RF switch + PL-259/SO-239 connectors
  Sat Ant   : 3U canted tape-measure turnstile (-0.9 dBi, VSWR 1.46, circular)
  Sat RX    : 0.30 m RG-316 + 50 ohm splitter + bare LoRa IC (6.0 dB NF)

Assumptions / limitations:
  - Circular Keplerian orbit (eccentricity = 0); J2 & drag not modelled
  - Earth sidereal rotation included in GS position, ENU frame, and Doppler
  - Uniform -0.9 dBi conservative turnstile gain (no attitude model needed)

Dependency : numpy only   ->   pip install numpy
Run        : python cubesat_propagator.py
================================================================================
"""

import numpy as np


# ==============================================================================
# SECTION 1 -- PHYSICAL CONSTANTS
# ==============================================================================

PI      = np.pi
R_E     = 6_371_000.0       # Earth mean radius                        [m]
MU      = 3.986004418e14    # Standard gravitational parameter GM_E    [m^3/s^2]
OMEGA_E = 7.2921150e-5      # Earth sidereal rotation rate             [rad/s]
C_LIGHT = 299_792_458.0     # Speed of light in vacuum                 [m/s]
k_B     = 1.380649e-23      # Boltzmann constant                       [J/K]


# ==============================================================================
# SECTION 2 -- GROUND STATION  (Pilani, Rajasthan)
# ==============================================================================

GS_LAT_DEG   = 28.3802     # Geodetic latitude                         [deg N]
GS_LON_DEG   = 75.6092     # Longitude                                 [deg E]
GS_ALT_M     = 333.0       # Altitude above mean sea level             [m]
MIN_ELEV_DEG = 5.0         # Minimum elevation to count as a pass      [deg]

GS_LAT   = np.radians(GS_LAT_DEG)
GS_LON   = np.radians(GS_LON_DEG)
MIN_ELEV = np.radians(MIN_ELEV_DEG)


# ==============================================================================
# SECTION 3 -- 3U CUBESAT 433 MHz LORA UPLINK BUDGET PARAMETERS (SF11)
# ==============================================================================

FREQ             = 433.0e6   # Carrier frequency                       [Hz]

# Ground Station TX Chain (HackRF One -> ZHL-20W-13+ -> RF Switch -> RG-58 -> Yagi)
HPA_MODEL        = "Mini-Circuits ZHL-20W-13+"
HPA_GAIN_DB      = 50.0      # Typical small-signal gain               [dB]
HPA_P1DB_DBM     = 41.0      # Operating output power (~12.59 W)       [dBm]
HPA_PSAT_DBM     = 43.0      # Saturated output power (~20.0 W)        [dBm]

GS_ANT_GAIN_DBI  = 8.0       # Modified 5-el Tejtronics Yagi (conserv.)[dBi]
GS_ANT_VSWR      = 1.3       # Typical < 1.3:1
GS_ANT_HPBW_DEG  = 50.0      # Half-power beamwidth (conservative)     [deg]

ROTATOR_MODEL    = "SatNOGS Rotator v3"
GS_POINT_ERR_DEG = 1.0       # Closed-loop encoder tracking error      [deg]

GS_SWITCH_LOSS   = 0.50      # SPDT RF switch insertion loss           [dB]
GS_COAX_LEN_M    = 10.0      # RG-58 coax run length                   [m]
GS_RG58_DB_PER_M = 0.334     # RG-58 attenuation at 433 MHz            [dB/m]
GS_CONN_LOSS     = 0.50      # PL-259/SO-239 + SMA jumper loss         [dB]

# Channel Losses (433 MHz Earth-to-Space)
L_POL_DB         = 3.00      # Linear GS Yagi -> circular turnstile    [dB]
L_ATM_IONO_DB    = 0.50      # Atmospheric + ionospheric loss          [dB]

# 3U Spacecraft RX Chain (Canted Turnstile -> RG-316/Delay Line -> Splitter -> RX)
SAT_ANT_GAIN_DBI = -0.90     # Turnstile conservative gain (2.1 - 3)   [dBi]
SAT_ANT_VSWR     = 1.46      # 73 ohm dipole on 50 ohm splitter port
SAT_COAX_LEN_M   = 0.30      # Internal RG-316 path incl. delay line   [m]
SAT_RG316_DB_M   = 0.60      # RG-316 attenuation at 433 MHz           [dB/m]
SAT_SPLIT_EXCESS = 0.40      # 50 ohm splitter excess insertion loss   [dB]
SAT_MISC_LOSS    = 0.50      # Eyelets, internal connectors, switch    [dB]

SAT_T_ANT_K      = 290.0     # Baseline Earth-facing thermal noise     [K]
SAT_T0_K         = 290.0     # Physical feedline reference temp        [K]
SAT_RX_NF_DB     = 6.00      # Bare LoRa transceiver IC noise figure   [dB]
SAT_IMPL_LOSS_DB = 2.00      # Sync, Doppler tracking, demod margin    [dB]

# LoRa Uplink Waveform (HackRF One + gr-lora_sdr)
LORA_BW_HZ       = 125.0e3   # LoRa channel bandwidth (+/- 62.5 kHz)   [Hz]
LORA_SF_DEFAULT  = 11        # Primary uplink Spreading Factor (LDRO ON)
LORA_REQ_SNR_DB  = {
    7:  -7.5,
    8:  -10.0,
    9:  -12.5,
    10: -15.0,
    11: -17.5,
    12: -20.0,
}

# 433 MHz Terrestrial RFI Sensitivity Scenarios (Effective T_ant [K])
RFI_SCENARIOS = [
    ("Quiet Earth (Baseline)", 290.0),
    ("Mild RFI",               500.0),
    ("Moderate RFI",           1000.0),
    ("Heavy Urban / ISM RFI",  3000.0),
    ("Severe Co-Channel RFI",  10000.0),
]


# ==============================================================================
# SECTION 4 -- FIVE ORBITAL INITIAL CONDITIONS (450 km CIRCULAR LEO)
# ==============================================================================

INITIAL_CONDITIONS = [
    {
        "name"    : "IC-1  ISS-inclined  inc=51.6 deg  RAAN=60 deg",
        "h_km"    : 450.0,
        "inc_deg" : 51.6,
        "raan_deg": 60.0,
        "aop_deg" : 0.0,
        "ta_deg"  : 0.0,
    },
    {
        "name"    : "IC-2  Sun-synchronous  inc=97.2 deg  RAAN=120 deg",
        "h_km"    : 450.0,
        "inc_deg" : 97.2,    # SSO inclination at 450 km altitude
        "raan_deg": 120.0,
        "aop_deg" : 0.0,
        "ta_deg"  : 0.0,
    },
    {
        "name"    : "IC-3  ISS-inclined  inc=51.6 deg  RAAN=150 deg  (afternoon)",
        "h_km"    : 450.0,
        "inc_deg" : 51.6,
        "raan_deg": 150.0,   # +90 deg RAAN shift from IC-1 (~6 h pass shift)
        "aop_deg" : 0.0,
        "ta_deg"  : 0.0,
    },
    {
        "name"    : "IC-4  Near-polar  inc=85.0 deg  RAAN=0 deg",
        "h_km"    : 450.0,
        "inc_deg" : 85.0,
        "raan_deg": 0.0,
        "aop_deg" : 0.0,
        "ta_deg"  : 0.0,
    },
    {
        "name"    : "IC-5  Low-inclination  inc=28.5 deg  RAAN=75 deg",
        "h_km"    : 450.0,
        "inc_deg" : 28.5,    # Just above Pilani latitude (28.38 N)
        "raan_deg": 75.0,
        "aop_deg" : 0.0,
        "ta_deg"  : 0.0,
    },
]


# ==============================================================================
# SECTION 5 -- ORBITAL MECHANICS
# ==============================================================================

def orbital_period(h_m):
    """Orbital period [s] of a circular orbit at altitude h_m [m]."""
    a = R_E + h_m
    return 2.0 * PI * np.sqrt(a**3 / MU)


def keplerian_to_eci(h_m, inc_deg, raan_deg, aop_deg, ta_deg):
    """
    Convert circular Keplerian elements to an ECI Cartesian position [m].
    Applies active PQW -> ECI rotation: r_ECI = Rz(+RAAN) @ Rx(+inc) @ r_PQW.
    """
    r_orb = R_E + h_m
    inc   = np.radians(inc_deg)
    raan  = np.radians(raan_deg)
    u     = np.radians(aop_deg + ta_deg)   # Argument of latitude

    r_peri = np.array([r_orb * np.cos(u),
                       r_orb * np.sin(u),
                       0.0])

    Rz_act = np.array([[np.cos(raan), -np.sin(raan), 0.0],
                       [np.sin(raan),  np.cos(raan), 0.0],
                       [0.0,           0.0,          1.0]])

    Rx_act = np.array([[1.0, 0.0,          0.0        ],
                       [0.0, np.cos(inc), -np.sin(inc)],
                       [0.0, np.sin(inc),  np.cos(inc)]])

    return Rz_act @ Rx_act @ r_peri


def sat_eci_at_t(t, ic):
    """Satellite ECI position [m] at time t [s] from epoch."""
    h_m   = ic["h_km"] * 1e3
    T_orb = orbital_period(h_m)
    omega = 2.0 * PI / T_orb
    ta_t  = ic["ta_deg"] + np.degrees(omega * t)

    return keplerian_to_eci(
        h_m      = h_m,
        inc_deg  = ic["inc_deg"],
        raan_deg = ic["raan_deg"],
        aop_deg  = ic["aop_deg"],
        ta_deg   = ta_t,
    )


def gs_eci_at_t(t):
    """Pilani ground station ECI position [m] at time t [s]."""
    lon = GS_LON + OMEGA_E * t
    r   = R_E + GS_ALT_M
    return r * np.array([
        np.cos(GS_LAT) * np.cos(lon),
        np.cos(GS_LAT) * np.sin(lon),
        np.sin(GS_LAT),
    ])


def elevation_azimuth_range(sat, gs):
    """
    Compute topocentric elevation [rad], azimuth [rad], and slant range [m].
    Uses instantaneous GS ECI longitude so local ENU axes rotate with Earth.
    """
    delta = sat - gs
    rng_m = float(np.linalg.norm(delta))

    lat = GS_LAT
    lon = float(np.arctan2(gs[1], gs[0]))

    e_hat = np.array([-np.sin(lon),
                       np.cos(lon),
                       0.0])
    n_hat = np.array([-np.sin(lat) * np.cos(lon),
                      -np.sin(lat) * np.sin(lon),
                       np.cos(lat)])
    u_hat = np.array([ np.cos(lat) * np.cos(lon),
                       np.cos(lat) * np.sin(lon),
                       np.sin(lat)])

    east  = float(np.dot(delta, e_hat))
    north = float(np.dot(delta, n_hat))
    up    = float(np.dot(delta, u_hat))

    el_rad = float(np.arcsin(np.clip(up / rng_m, -1.0, 1.0)))
    az_rad = float(np.arctan2(east, north) % (2.0 * PI))

    return el_rad, az_rad, rng_m


def doppler_shift_hz(t, ic):
    """
    Instantaneous Doppler frequency shift [Hz] at time t [s] via centered
    finite difference, including both orbital and Earth-rotation velocities.
    Positive = approaching GS; Negative = receding.
    """
    dt    = 0.5
    rng_m = sat_eci_at_t(t - 0.5 * dt, ic) - gs_eci_at_t(t - 0.5 * dt)
    rng_0 = sat_eci_at_t(t, ic)            - gs_eci_at_t(t)
    rng_p = sat_eci_at_t(t + 0.5 * dt, ic) - gs_eci_at_t(t + 0.5 * dt)

    v_rel = (rng_p - rng_m) / dt
    r_hat = rng_0 / np.linalg.norm(rng_0)
    vr    = float(np.dot(v_rel, r_hat))
    return -FREQ * vr / C_LIGHT


# ==============================================================================
# SECTION 6 -- 3U UPLINK LINK BUDGET MODEL (SF11 DEFAULT)
# ==============================================================================

def slant_range_m(h_m, elevation_deg):
    """Analytical sea-level spherical-Earth slant range [m] for static sweeps."""
    el_rad = np.radians(elevation_deg)
    r_sat  = R_E + h_m
    term   = np.sqrt(r_sat**2 - (R_E * np.cos(el_rad))**2)
    return float(term - R_E * np.sin(el_rad))


def max_horizon_doppler_khz(h_m):
    """Peak LEO horizon Doppler shift [kHz] at altitude h_m [m]."""
    r_sat     = R_E + h_m
    v_orb     = np.sqrt(MU / r_sat)
    v_los_max = v_orb * (R_E / r_sat)
    return float((FREQ * (v_los_max / C_LIGHT)) / 1e3)


def fspl_db(distance_m, freq_hz=FREQ):
    """Free-Space Path Loss [dB]."""
    wavelength_m = C_LIGHT / freq_hz
    return float(20.0 * np.log10((4.0 * PI * distance_m) / wavelength_m))


def mismatch_loss_db(vswr):
    """RF mismatch loss [dB] from VSWR."""
    gamma = (vswr - 1.0) / (vswr + 1.0)
    return float(-10.0 * np.log10(1.0 - gamma**2))


def pointing_loss_db(error_deg, hpbw_deg):
    """Gaussian main-lobe pointing loss approximation [dB]."""
    return float(12.0 * (error_deg / hpbw_deg) ** 2)


def uplink_link_budget(
    elevation_deg=None,
    range_m=None,
    h_km=450.0,
    sf=LORA_SF_DEFAULT,
    t_ant_k=SAT_T_ANT_K,
):
    """
    Compute the 433 MHz 3U CubeSat uplink budget.
    Pass either `range_m` (from the orbit propagator) or `elevation_deg`
    (for analytical elevation sweeps at altitude `h_km`).
    """
    if range_m is None:
        if elevation_deg is None:
            raise ValueError("Provide either elevation_deg or range_m.")
        range_m = slant_range_m(h_km * 1e3, elevation_deg)

    # 1. Ground Station TX Chain & EIRP
    req_hpa_input_dbm = HPA_P1DB_DBM - (HPA_GAIN_DB - 1.0)
    coax_loss_db      = GS_COAX_LEN_M * GS_RG58_DB_PER_M
    gs_vswr_loss_db   = mismatch_loss_db(GS_ANT_VSWR)
    point_loss_db     = pointing_loss_db(GS_POINT_ERR_DEG, GS_ANT_HPBW_DEG)
    tx_line_loss_db   = GS_SWITCH_LOSS + coax_loss_db + GS_CONN_LOSS + gs_vswr_loss_db
    eirp_dbm          = HPA_P1DB_DBM - tx_line_loss_db + GS_ANT_GAIN_DBI - point_loss_db

    # 2. Path & Propagation Losses
    l_fspl_db       = fspl_db(range_m, FREQ)
    total_path_loss = l_fspl_db + L_POL_DB + L_ATM_IONO_DB

    # 3. 3U Spacecraft RX Chain
    sat_coax_loss   = SAT_COAX_LEN_M * SAT_RG316_DB_M
    sat_diss_loss   = sat_coax_loss + SAT_SPLIT_EXCESS + SAT_MISC_LOSS
    sat_vswr_loss   = mismatch_loss_db(SAT_ANT_VSWR)
    sat_total_loss  = sat_diss_loss + sat_vswr_loss
    rx_power_dbm    = eirp_dbm - total_path_loss + SAT_ANT_GAIN_DBI - sat_total_loss

    # 4. Spacecraft Receiver Noise Floor (referred to RX input)
    l_rx_lin        = 10.0 ** (sat_diss_loss / 10.0)
    nf_lin          = 10.0 ** (SAT_RX_NF_DB / 10.0)
    t_rx_k          = SAT_T0_K * (nf_lin - 1.0)
    t_sys_k         = (t_ant_k / l_rx_lin) + SAT_T0_K * (1.0 - 1.0 / l_rx_lin) + t_rx_k

    n0_dbm_hz       = float(10.0 * np.log10(k_B * t_sys_k) + 30.0)
    noise_floor_dbm = float(n0_dbm_hz + 10.0 * np.log10(LORA_BW_HZ))

    # 5. SNR, C/N0, and LoRa Margin
    rx_snr_db       = rx_power_dbm - noise_floor_dbm
    cn0_db_hz       = rx_power_dbm - n0_dbm_hz
    req_snr_db      = LORA_REQ_SNR_DB[sf]
    link_margin_db  = rx_snr_db - req_snr_db - SAT_IMPL_LOSS_DB

    return {
        "elevation_deg"     : elevation_deg,
        "slant_range_km"    : range_m / 1e3,
        "req_hpa_input_dbm" : req_hpa_input_dbm,
        "tx_power_dbm"      : HPA_P1DB_DBM,
        "coax_loss_db"      : coax_loss_db,
        "gs_vswr_loss_db"   : gs_vswr_loss_db,
        "pointing_loss_db"  : point_loss_db,
        "eirp_dbm"          : eirp_dbm,
        "fspl_db"           : l_fspl_db,
        "sat_diss_loss_db"  : sat_diss_loss,
        "sat_vswr_loss_db"  : sat_vswr_loss,
        "rx_power_dbm"      : rx_power_dbm,
        "t_sys_k"           : t_sys_k,
        "noise_floor_dbm"   : noise_floor_dbm,
        "cn0_db_hz"         : cn0_db_hz,
        "rx_snr_db"         : rx_snr_db,
        "sf"                : sf,
        "req_snr_db"        : req_snr_db,
        "link_margin_db"    : link_margin_db,
    }


# ==============================================================================
# SECTION 7 -- PASS FINDER WITH PER-PASS SF11 UPLINK EVALUATION
# ==============================================================================

def _build_pass_record(t_start, max_el, t_peak, az_rise, profile, dt_s, sf):
    """Package a completed pass profile into a summary dictionary."""
    dur_s = len(profile) * dt_s
    if dur_s <= 30.0:
        return None

    az_set  = profile[-1][2]
    dops    = np.array([p[4] for p in profile])
    margins = np.array([p[6] for p in profile])
    rngs    = np.array([p[3] for p in profile])

    max_dop_rate = (
        float(np.max(np.abs(np.diff(dops) / dt_s)))
        if len(dops) > 1 else 0.0
    )

    worst_rfi_lb = uplink_link_budget(
        range_m=float(np.max(rngs)),
        sf=sf,
        t_ant_k=10000.0,
    )

    return {
        "start_s"          : t_start,
        "end_s"            : profile[-1][0],
        "dur_s"            : dur_s,
        "max_el_deg"       : float(np.degrees(max_el)),
        "az_rise"          : az_rise,
        "az_set"           : az_set,
        "t_peak_s"         : t_peak,
        "day"              : int(t_start // 86400) + 1,
        "max_abs_dop_hz"   : float(np.max(np.abs(dops))),
        "max_dop_rate_hz_s": max_dop_rate,
        "min_margin_db"    : float(np.min(margins)),
        "max_margin_db"    : float(np.max(margins)),
        "min_margin_rfi_db": worst_rfi_lb["link_margin_db"],
        "profile"          : profile,
    }


def find_passes(ic, sim_days=7, dt_s=10.0, sf=LORA_SF_DEFAULT):
    """
    Find all passes above MIN_ELEV_DEG over Pilani and evaluate the 3U uplink
    link budget (at baseline 290 K and severe 10,000 K RFI) along every pass.
    """
    T_MAX   = sim_days * 86400.0
    passes  = []
    in_pass = False
    t_start = 0.0
    max_el  = 0.0
    t_peak  = 0.0
    az_rise = 0.0
    profile = []

    for t in np.arange(0.0, T_MAX + dt_s, dt_s):
        sat         = sat_eci_at_t(t, ic)
        gs          = gs_eci_at_t(t)
        el, az, rng = elevation_azimuth_range(sat, gs)

        if el >= MIN_ELEV:
            if not in_pass:
                in_pass = True
                t_start = float(t)
                max_el  = el
                t_peak  = float(t)
                az_rise = float(np.degrees(az))
                profile = []
            if el > max_el:
                max_el = el
                t_peak = float(t)

            dop = doppler_shift_hz(t, ic)
            lb  = uplink_link_budget(range_m=rng, sf=sf, t_ant_k=SAT_T_ANT_K)
            profile.append((
                float(t),
                float(np.degrees(el)),
                float(np.degrees(az)),
                rng,
                dop,
                lb["rx_power_dbm"],
                lb["link_margin_db"],
            ))
        elif in_pass:
            in_pass = False
            rec = _build_pass_record(t_start, max_el, t_peak, az_rise, profile, dt_s, sf)
            if rec is not None:
                passes.append(rec)

    # Flush a pass still active at the end of the simulation window
    if in_pass and profile:
        rec = _build_pass_record(t_start, max_el, t_peak, az_rise, profile, dt_s, sf)
        if rec is not None:
            passes.append(rec)

    return passes


# ==============================================================================
# SECTION 8 -- REPORTING & MAIN EXECUTION
# ==============================================================================

def fmt_epoch(t_s):
    """Format elapsed seconds from epoch as 'D<day> HH:MM'."""
    day = int(t_s // 86400) + 1
    rem = t_s % 86400
    hh  = int(rem // 3600)
    mm  = int((rem % 3600) // 60)
    return f"D{day} {hh:02d}:{mm:02d}"


def print_static_uplink_report(h_km=450.0, sf=LORA_SF_DEFAULT):
    """Print the detailed 10-deg baseline budget, elevation sweep, and RFI check."""
    res     = uplink_link_budget(elevation_deg=10.0, h_km=h_km, sf=sf, t_ant_k=SAT_T_ANT_K)
    max_dop = max_horizon_doppler_khz(h_km * 1e3)

    print("=" * 72)
    print(f"3U CUBESAT UPLINK LINK BUDGET @ {FREQ/1e6:.1f} MHz | Elev: 10.0 deg | SF{sf}")
    print("=" * 72)
    print(f"HPA Selected                  : {HPA_MODEL}")
    print(f"Rotator                       : {ROTATOR_MODEL} (+/- {GS_POINT_ERR_DEG:.1f} deg)")
    print(f"Target HPA Input Drive        : {res['req_hpa_input_dbm']:+.2f} dBm (HackRF + pad)")
    print(f"HPA Output Power (P1dB)       : {res['tx_power_dbm']:+.2f} dBm ({10**((res['tx_power_dbm']-30)/10):.2f} W)")
    print(f"GS RG-58 Coax ({GS_COAX_LEN_M:.1f} m)         : -{res['coax_loss_db']:.2f} dB")
    print(f"GS Switch + Conn + VSWR       : -{(GS_SWITCH_LOSS + GS_CONN_LOSS + res['gs_vswr_loss_db']):.2f} dB")
    print(f"GS Antenna Gain (5-el Yagi)   : +{GS_ANT_GAIN_DBI:.2f} dBi")
    print(f"GS Pointing Loss              : -{res['pointing_loss_db']:.3f} dB")
    print(f"Ground Station EIRP           : {res['eirp_dbm']:+.2f} dBm ({res['eirp_dbm']-30:+.2f} dBW)")
    print("-" * 72)
    print(f"Slant Range ({h_km:.0f} km orbit)    : {res['slant_range_km']:.1f} km (Max Doppler: +/-{max_dop:.1f} kHz)")
    print(f"Free-Space Path Loss (FSPL)   : -{res['fspl_db']:.2f} dB")
    print(f"Polarization Loss (Lin->Circ) : -{L_POL_DB:.2f} dB")
    print(f"Atm + Ionospheric Loss        : -{L_ATM_IONO_DB:.2f} dB")
    print("-" * 72)
    print(f"Sat Turnstile Gain            : {SAT_ANT_GAIN_DBI:+.2f} dBi")
    print(f"Sat Mismatch Loss (VSWR {SAT_ANT_VSWR:.2f}) : -{res['sat_vswr_loss_db']:.2f} dB")
    print(f"Sat RG-316 + Splitter + Misc  : -{res['sat_diss_loss_db']:.2f} dB")
    print(f"Received Power (P_rx)         : {res['rx_power_dbm']:+.2f} dBm")
    print(f"System Noise Temp (T_sys)     : {res['t_sys_k']:.1f} K")
    print(f"Noise Floor ({LORA_BW_HZ/1e3:.0f} kHz BW)      : {res['noise_floor_dbm']:+.2f} dBm")
    print(f"Received C/N0                 : {res['cn0_db_hz']:.2f} dB-Hz")
    print(f"Received SNR                  : {res['rx_snr_db']:+.2f} dB")
    print(f"Required SNR (LoRa SF{sf})      : {res['req_snr_db']:+.2f} dB")
    print(f"Implementation Loss           : -{SAT_IMPL_LOSS_DB:.2f} dB")
    print(f"LINK MARGIN (SF{sf})            : {res['link_margin_db']:+.2f} dB")
    print("=" * 72)

    print("\nElevation Sweep (Margin in dB across LoRa SF7 - SF12, T_ant = 290 K):")
    hdr = f"{'Elev':>6} | {'Range':>8} | {'P_rx':>10} | {'SNR':>8} | {'SF7':>6} | {'SF9':>6} | {'SF10':>6} | {'SF11':>6} | {'SF12':>6}"
    print(hdr)
    print("-" * len(hdr))
    for el in [5, 10, 20, 45, 90]:
        r = uplink_link_budget(elevation_deg=el, h_km=h_km, sf=sf, t_ant_k=SAT_T_ANT_K)
        m = {s: r["rx_snr_db"] - req - SAT_IMPL_LOSS_DB for s, req in LORA_REQ_SNR_DB.items()}
        print(
            f"{el:4d} d | {r['slant_range_km']:6.0f}km | {r['rx_power_dbm']:+7.2f}dBm | "
            f"{r['rx_snr_db']:+6.2f}dB | {m[7]:+6.1f} | {m[9]:+6.1f} | {m[10]:+6.1f} | {m[11]:+6.1f} | {m[12]:+6.1f}"
        )

    print(f"\nInterference (RFI) Sensitivity @ 10.0 deg Elevation (P_rx = {res['rx_power_dbm']:+.2f} dBm):")
    rhdr = (
        f"{'Scenario':<23} | {'T_ant':>7} | {'T_sys':>7} | {'NoiseFlr':>10} | "
        f"{'Delta':>6} | {'SF7':>6} | {'SF9':>6} | {'SF10':>6} | {'SF11':>6} | {'SF12':>6}"
    )
    print(rhdr)
    print("-" * len(rhdr))
    for label, t_ant in RFI_SCENARIOS:
        r = uplink_link_budget(elevation_deg=10.0, h_km=h_km, sf=sf, t_ant_k=t_ant)
        delta_db = r["rx_snr_db"] - res["rx_snr_db"]
        m = {s: r["rx_snr_db"] - req - SAT_IMPL_LOSS_DB for s, req in LORA_REQ_SNR_DB.items()}
        print(
            f"{label:<23} | {t_ant:5.0f} K | {r['t_sys_k']:5.0f} K | {r['noise_floor_dbm']:+7.2f}dBm | "
            f"{delta_db:+5.1f}d | {m[7]:+6.1f} | {m[9]:+6.1f} | {m[10]:+6.1f} | {m[11]:+6.1f} | {m[12]:+6.1f}"
        )


def print_ic_passes(ic, passes, sim_days=7, max_rows=None, sf=LORA_SF_DEFAULT):
    """Print 7-day Pilani pass summary and detailed pass table for one IC."""
    hdr = (
        f"{'#':>2} | {'AOS':<9} | {'Dur':>6} | {'MaxEl':>6} | {'Az R->S':>11} | "
        f"{'Max|Dop|':>9} | {'MaxRate':>10} | {'SF'+str(sf)+' Min..Max':>14} | {'10kK RFI':>8}"
    )
    width = len(hdr)

    print("\n" + "=" * width)
    print(f"ORBIT SCENARIO: {ic['name']}")
    print(f"Period: {orbital_period(ic['h_km']*1e3)/60.0:.2f} min | Sim: {sim_days} days | Min Elev: {MIN_ELEV_DEG:.1f} deg")
    print("=" * width)

    if not passes:
        print("No passes above minimum elevation in simulation window.")
        return

    durs       = [p["dur_s"] for p in passes]
    max_els    = [p["max_el_deg"] for p in passes]
    max_dops   = [p["max_abs_dop_hz"] for p in passes]
    max_rates  = [p["max_dop_rate_hz_s"] for p in passes]
    min_margs  = [p["min_margin_db"] for p in passes]
    peak_margs = [p["max_margin_db"] for p in passes]
    rfi_margs  = [p["min_margin_rfi_db"] for p in passes]

    print(
        f"Total Passes: {len(passes)} ({len(passes)/sim_days:.2f}/day) | "
        f"Mean Dur: {np.mean(durs)/60:.1f} min (Max: {np.max(durs)/60:.1f} min) | "
        f"Peak Elev: {np.max(max_els):.1f} deg"
    )
    print(
        f"SF{sf} Uplink Margin (290 K)  : {np.min(min_margs):+.1f} dB (worst AOS) to {np.max(peak_margs):+.1f} dB (best TCA)"
    )
    print(
        f"SF{sf} Worst-Case (10k K RFI) : {np.min(rfi_margs):+.1f} dB | "
        f"Peak |Doppler|: {np.max(max_dops)/1e3:.2f} kHz | "
        f"Peak Drift: {np.max(max_rates):.1f} Hz/s"
    )

    print()
    print(hdr)
    print("-" * width)
    rows = passes if max_rows is None else passes[:max_rows]
    for idx, p in enumerate(rows, start=1):
        print(
            f"{idx:2d} | {fmt_epoch(p['start_s']):<9} | {p['dur_s']/60:4.1f} m | "
            f"{p['max_el_deg']:5.1f}d | {p['az_rise']:4.0f}->{p['az_set']:4.0f}d | "
            f"{p['max_abs_dop_hz']/1e3:6.2f}kHz | {p['max_dop_rate_hz_s']:6.1f}Hz/s | "
            f"{p['min_margin_db']:+5.1f}..{p['max_margin_db']:+5.1f}dB | "
            f"{p['min_margin_rfi_db']:+6.1f}dB"
        )
    if max_rows is not None and len(passes) > max_rows:
        print(f"... ({len(passes) - max_rows} additional passes omitted; increase max_rows to show all)")


def main():
    sim_days = 7
    dt_s     = 10.0

    # 1. Print baseline 3U SF11 uplink link budget + elevation & RFI sweeps
    print_static_uplink_report(h_km=450.0, sf=LORA_SF_DEFAULT)

    # 2. Propagate all 5 orbital initial conditions over Pilani
    summary_rows = []
    for ic in INITIAL_CONDITIONS:
        passes = find_passes(ic, sim_days=sim_days, dt_s=dt_s, sf=LORA_SF_DEFAULT)
        print_ic_passes(ic, passes, sim_days=sim_days, sf=LORA_SF_DEFAULT)
        if passes:
            summary_rows.append((
                ic["name"][:4],
                len(passes),
                np.mean([p["dur_s"] for p in passes]) / 60.0,
                np.max([p["max_el_deg"] for p in passes]),
                np.min([p["min_margin_db"] for p in passes]),
                np.max([p["max_margin_db"] for p in passes]),
                np.min([p["min_margin_rfi_db"] for p in passes]),
                np.max([p["max_dop_rate_hz_s"] for p in passes]),
            ))

    # 3. Cross-IC comparison summary
    shdr = (
        f"{'IC':<4} | {'Passes':>6} | {'AvgDur':>7} | {'MaxEl':>6} | "
        f"{'MinMgn':>7} | {'MaxMgn':>7} | {'10kK RFI':>8} | {'MaxDrift':>10}"
    )
    print("\n" + "=" * len(shdr))
    print(f"7-DAY PILANI UPLINK SUMMARY (3U, 450 km, LoRa SF{LORA_SF_DEFAULT}, BW=125 kHz)")
    print("=" * len(shdr))
    print(shdr)
    print("-" * len(shdr))
    for ic_id, n_p, avg_d, max_el, min_m, max_m, rfi_m, max_dr in summary_rows:
        print(
            f"{ic_id:<4} | {n_p:6d} | {avg_d:5.1f} m | {max_el:5.1f}d | "
            f"{min_m:+6.1f}d | {max_m:+6.1f}d | {rfi_m:+7.1f}d | {max_dr:6.1f}Hz/s"
        )


if __name__ == "__main__":
    main()
