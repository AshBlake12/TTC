import math
from dataclasses import dataclass, replace

# Physical Constants
C_MPS = 299_792_458.0          # Speed of light (m/s)
K_BOLTZMANN = 1.380649e-23     # Boltzmann constant (J/K)
R_EARTH_KM = 6371.0            # Mean Earth radius (km)
MU_EARTH_KM3_S2 = 398_600.4418 # Standard gravitational parameter (km^3/s^2)

# Semtech SX126x / SX127x standard LoRa demodulation SNR thresholds (dB)
LORA_REQ_SNR_DB = {
    7: -7.5,
    8: -10.0,
    9: -12.5,
    10: -15.0,
    11: -17.5,
    12: -20.0,
}

# Effective satellite antenna noise temperatures (K) for 433 MHz RFI sweep
RFI_SCENARIOS = [
    ("Quiet Earth (Baseline)", 290.0),
    ("Mild RFI", 500.0),
    ("Moderate RFI", 1000.0),
    ("Heavy Urban / ISM RFI", 3000.0),
    ("Severe Co-Channel RFI", 10000.0),
]


@dataclass
class HPAConfig:
    """Generic 433 MHz HPA: Mini-Circuits ZHL-20W-13+."""
    model: str = "Mini-Circuits ZHL-20W-13+"
    gain_db: float = 50.0
    p1db_dbm: float = 41.0      # ~12.6 W (operating point)
    psat_dbm: float = 43.0      # ~20.0 W


@dataclass
class GroundStationConfig:
    """Tejtronics 5-element Yagi + SatNOGS Rotator v3 + HackRF One TX chain."""
    freq_mhz: float = 433.0
    hpa: HPAConfig = None

    # Antenna (modified 5-element Tejtronics Yagi, linear V/H)
    ant_gain_dbi: float = 8.0          # Conservative value (CST approx: 9.45 dBi)
    ant_vswr: float = 1.3              # Typical < 1.3:1
    ant_hpbw_deg: float = 50.0         # Conservative (5-element cut is slightly wider)

    # Rotator (SatNOGS Rotator v3: < 1 deg accuracy, ~7 deg/s slew rate)
    rotator_model: str = "SatNOGS Rotator v3"
    pointing_error_deg: float = 1.0    # Raise to 2-3 deg if running open-loop without encoders

    # TX Feedline (HPA -> RF Switch -> RG-58 -> PL-259/SO-239 -> Yagi)
    rf_switch_loss_db: float = 0.5     # Assumed SPDT RF switch insertion loss
    coax_length_m: float = 10.0        # Assumed RG-58 run length
    rg58_loss_db_per_m: float = 0.334  # RG-58 attenuation at 433 MHz (~33.4 dB/100m)
    connector_loss_db: float = 0.5     # PL-259/SO-239 + SMA transitions

    # Modulation (HackRF One + gr-lora_sdr)
    lora_bw_hz: float = 125_000.0      # +/- 62.5 kHz
    lora_sf: int = 11                  # Updated default: SF11 (requires LDRO enabled at 125 kHz)

    def __post_init__(self):
        if self.hpa is None:
            self.hpa = HPAConfig()


@dataclass
class SpacecraftConfig:
    """3U CubeSat canted tape-measure turnstile (circular pol) + UHF receiver."""
    altitude_km: float = 450.0         # Circular LEO altitude (~10.3 kHz max Doppler)

    # Canted Turnstile Antenna
    rx_ant_gain_dbi: float = -0.9      # 2.1 dBi dipole - 3 dB split (conservative omnidirectional)
    rx_ant_vswr: float = 1.46          # 73 ohm dipole on 50 ohm splitter port (Gamma ~ 0.19 -> 0.15 dB)

    # Internal RX Feedline (RG-316 + 119.4 mm 90-deg delay line + 50 ohm splitter)
    rx_coax_length_m: float = 0.30     # Assumed internal RG-316 path incl. delay line average
    rg316_loss_db_per_m: float = 0.60  # Typical RG-316 attenuation at 433 MHz
    rx_splitter_excess_loss_db: float = 0.40  # Assumed excess loss above ideal 3 dB split
    rx_misc_loss_db: float = 0.50      # Assumed eyelets, internal coax connectors, TX/RX switch

    # Spacecraft UHF Receiver Front-End
    rx_ant_temp_k: float = 290.0       # Baseline Earth-facing UHF thermal noise temp
    rx_nf_db: float = 6.0              # Typical bare LoRa transceiver IC NF
    impl_loss_db: float = 2.0          # Sync, Doppler tracking, and demod margin


@dataclass
class ChannelConfig:
    """433 MHz UHF Earth-to-space propagation losses."""
    pol_mismatch_loss_db: float = 3.0  # Linear GS Yagi -> circular turnstile (PLF = 0.5)
    atm_iono_loss_db: float = 0.5      # Atmospheric absorption + ionospheric scintillation


def slant_range_km(altitude_km: float, elevation_deg: float) -> float:
    """Compute geometric slant range (km) from ground station to satellite."""
    el_rad = math.radians(elevation_deg)
    r_sat = R_EARTH_KM + altitude_km
    term = math.sqrt(r_sat**2 - (R_EARTH_KM * math.cos(el_rad))**2)
    return term - R_EARTH_KM * math.sin(el_rad)


def max_doppler_khz(altitude_km: float, freq_mhz: float) -> float:
    """Estimate peak LEO Doppler shift (kHz) at horizon."""
    r_sat = R_EARTH_KM + altitude_km
    v_orb_km_s = math.sqrt(MU_EARTH_KM3_S2 / r_sat)
    v_los_max_m_s = v_orb_km_s * (R_EARTH_KM / r_sat) * 1e3
    return (freq_mhz * 1e6 * (v_los_max_m_s / C_MPS)) / 1e3


def fspl_db(distance_km: float, freq_mhz: float) -> float:
    """Free-Space Path Loss in dB."""
    wavelength_m = C_MPS / (freq_mhz * 1e6)
    distance_m = distance_km * 1e3
    return 20.0 * math.log10((4.0 * math.pi * distance_m) / wavelength_m)


def mismatch_loss_db(vswr: float) -> float:
    """RF mismatch loss in dB from VSWR."""
    gamma = (vswr - 1.0) / (vswr + 1.0)
    return -10.0 * math.log10(1.0 - gamma**2)


def pointing_loss_db(error_deg: float, hpbw_deg: float) -> float:
    """Standard Gaussian beam pointing loss approximation in dB."""
    return 12.0 * (error_deg / hpbw_deg) ** 2


def compute_uplink_budget(
    gs: GroundStationConfig,
    sat: SpacecraftConfig,
    ch: ChannelConfig,
    elevation_deg: float,
) -> dict:
    # 1. Ground Station TX Chain & EIRP
    tx_power_dbm = gs.hpa.p1db_dbm
    req_hpa_input_dbm = gs.hpa.p1db_dbm - (gs.hpa.gain_db - 1.0)

    coax_loss = gs.coax_length_m * gs.rg58_loss_db_per_m
    gs_vswr_loss = mismatch_loss_db(gs.ant_vswr)
    point_loss = pointing_loss_db(gs.pointing_error_deg, gs.ant_hpbw_deg)

    total_tx_line_loss = (
        gs.rf_switch_loss_db + coax_loss + gs.connector_loss_db + gs_vswr_loss
    )
    eirp_dbm = tx_power_dbm - total_tx_line_loss + gs.ant_gain_dbi - point_loss

    # 2. Geometry & Path Losses
    d_km = slant_range_km(sat.altitude_km, elevation_deg)
    l_fspl = fspl_db(d_km, gs.freq_mhz)
    total_path_loss = l_fspl + ch.pol_mismatch_loss_db + ch.atm_iono_loss_db

    # 3. Spacecraft Received Signal Power (at RX input)
    sat_coax_loss = sat.rx_coax_length_m * sat.rg316_loss_db_per_m
    sat_dissipative_loss = (
        sat_coax_loss + sat.rx_splitter_excess_loss_db + sat.rx_misc_loss_db
    )
    sat_vswr_loss = mismatch_loss_db(sat.rx_ant_vswr)
    total_rx_loss = sat_dissipative_loss + sat_vswr_loss

    rx_power_dbm = eirp_dbm - total_path_loss + sat.rx_ant_gain_dbi - total_rx_loss

    # 4. Spacecraft Receiver Noise Floor (referred to RX input)
    t0 = 290.0
    l_rx_lin = 10.0 ** (sat_dissipative_loss / 10.0)
    nf_lin = 10.0 ** (sat.rx_nf_db / 10.0)
    t_rx = t0 * (nf_lin - 1.0)
    t_sys = (sat.rx_ant_temp_k / l_rx_lin) + t0 * (1.0 - 1.0 / l_rx_lin) + t_rx

    n0_dbm_hz = 10.0 * math.log10(K_BOLTZMANN * t_sys) + 30.0
    noise_power_dbm = n0_dbm_hz + 10.0 * math.log10(gs.lora_bw_hz)

    # 5. SNR, C/N0, and LoRa Margin
    rx_snr_db = rx_power_dbm - noise_power_dbm
    cn0_db_hz = rx_power_dbm - n0_dbm_hz

    req_snr = LORA_REQ_SNR_DB[gs.lora_sf]
    link_margin_db = rx_snr_db - req_snr - sat.impl_loss_db

    return {
        "elevation_deg": elevation_deg,
        "slant_range_km": d_km,
        "max_doppler_khz": max_doppler_khz(sat.altitude_km, gs.freq_mhz),
        "hpa_model": gs.hpa.model,
        "req_hpa_input_dbm": req_hpa_input_dbm,
        "tx_power_dbm": tx_power_dbm,
        "coax_loss_db": coax_loss,
        "gs_vswr_loss_db": gs_vswr_loss,
        "pointing_loss_db": point_loss,
        "total_tx_line_loss_db": total_tx_line_loss,
        "eirp_dbm": eirp_dbm,
        "fspl_db": l_fspl,
        "total_path_loss_db": total_path_loss,
        "sat_coax_loss_db": sat_coax_loss,
        "sat_dissipative_loss_db": sat_dissipative_loss,
        "sat_vswr_loss_db": sat_vswr_loss,
        "total_rx_loss_db": total_rx_loss,
        "rx_power_dbm": rx_power_dbm,
        "t_sys_k": t_sys,
        "noise_power_dbm": noise_power_dbm,
        "cn0_db_hz": cn0_db_hz,
        "rx_snr_db": rx_snr_db,
        "req_snr_db": req_snr,
        "link_margin_db": link_margin_db,
    }


def print_rfi_sensitivity(
    gs: GroundStationConfig,
    sat: SpacecraftConfig,
    ch: ChannelConfig,
    elevation_deg: float = 10.0,
):
    """Sweep effective satellite antenna temperature to evaluate 433 MHz RFI impact."""
    base = compute_uplink_budget(gs, replace(sat, rx_ant_temp_k=290.0), ch, elevation_deg)

    print(f"\nInterference (RFI) Sensitivity Check @ {elevation_deg:.1f} deg Elevation (P_rx = {base['rx_power_dbm']:+.2f} dBm):")
    header = (
        f"{'Scenario':<23} | {'T_ant':>7} | {'T_sys':>7} | {'NoiseFlr':>9} | "
        f"{'Delta':>6} | {'SF7':>6} | {'SF9':>6} | {'SF10':>6} | {'SF11':>6} | {'SF12':>6}"
    )
    print(header)
    print("-" * len(header))

    for label, t_ant in RFI_SCENARIOS:
        r = compute_uplink_budget(gs, replace(sat, rx_ant_temp_k=t_ant), ch, elevation_deg)
        delta_db = r["rx_snr_db"] - base["rx_snr_db"]
        m = {sf: r["rx_snr_db"] - req - sat.impl_loss_db for sf, req in LORA_REQ_SNR_DB.items()}
        print(
            f"{label:<23} | {t_ant:5.0f} K | {r['t_sys_k']:5.0f} K | {r['noise_power_dbm']:+7.2f}dBm | "
            f"{delta_db:+5.1f}d | {m[7]:+6.1f} | {m[9]:+6.1f} | {m[10]:+6.1f} | {m[11]:+6.1f} | {m[12]:+6.1f}"
        )


def print_report(gs: GroundStationConfig, sat: SpacecraftConfig, ch: ChannelConfig):
    res = compute_uplink_budget(gs, sat, ch, elevation_deg=10.0)

    print("=" * 64)
    print(f"UPLINK LINK BUDGET @ {gs.freq_mhz:.1f} MHz | Elevation: {res['elevation_deg']:.1f} deg")
    print("=" * 64)
    print(f"HPA Selected                  : {res['hpa_model']}")
    print(f"Rotator                       : {gs.rotator_model} (+/- {gs.pointing_error_deg:.1f} deg)")
    print(f"Target HPA Input Drive        : {res['req_hpa_input_dbm']:+.2f} dBm (HackRF + pad)")
    print(f"HPA Output Power (P1dB)       : {res['tx_power_dbm']:+.2f} dBm ({10**((res['tx_power_dbm']-30)/10):.2f} W)")
    print(f"GS RG-58 Coax ({gs.coax_length_m:.1f} m)         : -{res['coax_loss_db']:.2f} dB")
    print(f"GS Switch + Conn + VSWR       : -{(gs.rf_switch_loss_db + gs.connector_loss_db + res['gs_vswr_loss_db']):.2f} dB")
    print(f"GS Antenna Gain (5-el Yagi)   : +{gs.ant_gain_dbi:.2f} dBi")
    print(f"GS Pointing Loss              : -{res['pointing_loss_db']:.3f} dB")
    print(f"Ground Station EIRP           : {res['eirp_dbm']:+.2f} dBm ({res['eirp_dbm']-30:+.2f} dBW)")
    print("-" * 64)
    print(f"Slant Range ({sat.altitude_km:.0f} km orbit)    : {res['slant_range_km']:.1f} km (Max Doppler: +/-{res['max_doppler_khz']:.1f} kHz)")
    print(f"Free-Space Path Loss (FSPL)   : -{res['fspl_db']:.2f} dB")
    print(f"Polarization Loss (Lin->Circ) : -{ch.pol_mismatch_loss_db:.2f} dB")
    print(f"Atm + Ionospheric Loss        : -{ch.atm_iono_loss_db:.2f} dB")
    print("-" * 64)
    print(f"Sat Turnstile Gain            : {sat.rx_ant_gain_dbi:+.2f} dBi")
    print(f"Sat Mismatch Loss (VSWR 1.46) : -{res['sat_vswr_loss_db']:.2f} dB")
    print(f"Sat RG-316 + Splitter + Misc  : -{res['sat_dissipative_loss_db']:.2f} dB")
    print(f"Received Power (P_rx)         : {res['rx_power_dbm']:+.2f} dBm")
    print(f"System Noise Temp (T_sys)     : {res['t_sys_k']:.1f} K")
    print(f"Noise Floor ({gs.lora_bw_hz/1e3:.0f} kHz BW)      : {res['noise_power_dbm']:+.2f} dBm")
    print(f"Received C/N0                 : {res['cn0_db_hz']:.2f} dB-Hz")
    print(f"Received SNR                  : {res['rx_snr_db']:+.2f} dB")
    print(f"Required SNR (LoRa SF{gs.lora_sf})      : {res['req_snr_db']:+.2f} dB")
    print(f"Implementation Loss           : -{sat.impl_loss_db:.2f} dB")
    print(f"LINK MARGIN (SF{gs.lora_sf})            : {res['link_margin_db']:+.2f} dB")
    print("=" * 64)

    print("\nElevation Sweep (Margin in dB across LoRa SF7 - SF12, T_ant = 290 K):")
    header = f"{'Elev':>6} | {'Range':>8} | {'P_rx':>9} | {'SNR':>7} | {'SF7':>6} | {'SF9':>6} | {'SF10':>6} | {'SF11':>6} | {'SF12':>6}"
    print(header)
    print("-" * len(header))
    for el in [5, 10, 20, 45, 90]:
        r = compute_uplink_budget(gs, sat, ch, elevation_deg=el)
        m = {sf: r["rx_snr_db"] - req - sat.impl_loss_db for sf, req in LORA_REQ_SNR_DB.items()}
        print(
            f"{el:4d} d | {r['slant_range_km']:6.0f}km | {r['rx_power_dbm']:+7.2f}dBm | "
            f"{r['rx_snr_db']:+5.2f}dB | {m[7]:+6.1f} | {m[9]:+6.1f} | {m[10]:+6.1f} | {m[11]:+6.1f} | {m[12]:+6.1f}"
        )

    print_rfi_sensitivity(gs, sat, ch, elevation_deg=10.0)


if __name__ == "__main__":
    gs_cfg = GroundStationConfig()
    sat_cfg = SpacecraftConfig()
    ch_cfg = ChannelConfig()
    print_report(gs_cfg, sat_cfg, ch_cfg)