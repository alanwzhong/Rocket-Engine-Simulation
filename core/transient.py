"""
TRANSIENT control volumes: combustion chamber (and optional pressurized feed tank).

Coupled to the steady-flow nozzle via a QUASI-STEADY assumption: at every
instant the nozzle responds instantly to the current chamber state, because
the gas residence time in the nozzle (~L/V ~ 1e-4 s) is far shorter than the
chamber filling/emptying time.

Governing equations (uniform-state, uniform-flow CV, ideal gas, KE/PE neglected):

  Chamber:   dm_c/dt = mdot_in - mdot_noz
             dU_c/dt = mdot_in*h_in - mdot_noz*h_c + Qdot,     Qdot = -hA*(T_c - T_wall)
  Tank:      dm_t/dt = -mdot_valve
             dU_t/dt = -mdot_valve*h_t                         (adiabatic tank)

  with U = m*cv*T, p = m*R*T/V  ->  dT/dt = (dU/dt - cv*T*dm/dt) / (m*cv)

Feed modes
----------
"pump"     : constant propellant mass flow at temperature T_feed while the
             main valve is open. Combustion is modeled as the inflow arriving
             at the adiabatic flame temperature (simple 'hot-gas inflow' model).
"blowdown" : cold-gas thruster. Gas tank -> valve (orifice) -> chamber -> nozzle.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np

_trapz = getattr(np, "trapezoid", None) or np.trapz  # numpy 1.x / 2.x compatible
from .numerics import output_times

from .gas import IdealGas
from .nozzle import NozzleGeometry, nozzle_mass_flow, solve_nozzle
from .flow_devices import orifice_mass_flow
from .atmosphere import ambient_at, altitude_at, pressure as atm_pressure


@dataclass
class EngineConfig:
    gas: IdealGas
    nozzle: NozzleGeometry
    chamber_volume: float = 0.01        # m^3
    ambient_pressure: float = 101325.0  # Pa
    feed_mode: str = "pump"             # "pump" | "blowdown"

    # pump-fed
    mdot_feed: float = 5.0              # kg/s
    T_feed: float = 3500.0              # K (flame temperature in hot-fire mode)
    throttle: float = 1.0               # 0..1

    # blowdown tank (cold gas)
    tank_volume: float = 0.05           # m^3
    tank_p_init: float = 200e5          # Pa
    tank_T_init: float = 300.0          # K
    valve_area: float = 5e-5            # m^2
    valve_cd: float = 0.8

    # chamber
    p_chamber_init: float = 101325.0    # Pa
    T_chamber_init: float = 300.0       # K
    hA_wall: float = 0.0                # W/K, chamber wall heat-loss conductance
    T_wall: float = 300.0               # K

    # schedule
    valve_open_time: float = 0.0        # s
    valve_close_time: float = 2.0       # s
    t_end: float = 3.0                  # s

    # optional prescribed climb (h_start, h_end) [m]; overrides ambient_pressure while it is set
    climb: tuple | None = None

    def __post_init__(self):
        if self.climb:
            self.ambient_pressure = atm_pressure(self.climb[0])


@dataclass
class SimResult:
    config: EngineConfig
    t: np.ndarray
    m_c: np.ndarray
    T_c: np.ndarray
    p_c: np.ndarray
    m_t: np.ndarray
    T_t: np.ndarray
    p_t: np.ndarray
    mdot_in: np.ndarray
    mdot_out: np.ndarray
    thrust: np.ndarray
    isp: np.ndarray
    Me: np.ndarray
    pe: np.ndarray
    regime: list
    # cumulative integrals carried as extra ODE states (for conservation checks)
    M_in: np.ndarray
    M_out: np.ndarray
    E_in: np.ndarray
    E_out: np.ndarray
    Q: np.ndarray
    warnings: list = field(default_factory=list)
    pa: np.ndarray | None = None          # Pa back pressure at each output time
    altitude: np.ndarray | None = None    # m (nan unless climbing)

    kind = "basic"

    @property
    def total_impulse(self):
        return float(_trapz(self.thrust, self.t))

    def summary(self):
        c = self.config
        k = int(np.argmax(self.thrust))
        return {"Model": "Basic", "Propellant": c.gas.name, "ε": c.nozzle.expansion_ratio,
                "d_t [mm]": c.nozzle.throat_diameter * 1000, "pa [bar]": c.ambient_pressure / 1e5,
                "p_c [bar]": self.p_c.max() / 1e5, "T_c [K]": self.T_c.max(),
                "Thrust [kN]": self.thrust[k] / 1e3, "Isp [s]": self.isp[k],
                "Impulse [N·s]": self.total_impulse, "Propellant used [kg]": self.M_in[-1],
                "Heat lost [kJ]": -self.Q[-1] / 1e3}


_M_FLOOR = 1e-12


def _empty_taper(m):
    return min(max((m - _M_FLOOR) / 1e-9, 0.0), 1.0)


def _valve_open(cfg: EngineConfig, t):
    return cfg.valve_open_time <= t < cfg.valve_close_time


def _inflow(cfg: EngineConfig, t, m_t, T_t, p_c):
    """Returns (mdot_in, T_in) into the chamber."""
    if not _valve_open(cfg, t):
        return 0.0, cfg.T_feed
    if cfg.feed_mode == "pump":
        return cfg.mdot_feed * cfg.throttle, cfg.T_feed
    p_t = m_t * cfg.gas.R * T_t / cfg.tank_volume
    mdot = orifice_mass_flow(p_t, T_t, p_c, cfg.valve_area * cfg.throttle, cfg.gas, cfg.valve_cd)
    return mdot * _empty_taper(m_t), T_t   # isenthalpic valve: h_in = h_tank


def _rhs(t, y, cfg: EngineConfig):
    m_c_raw, T_c, m_t_raw, T_t = y[:4]
    # floors guard against implicit-solver trial steps that overshoot below zero
    m_c, T_c, m_t, T_t = max(m_c_raw, _M_FLOOR), max(T_c, 1.0), max(m_t_raw, _M_FLOOR), max(T_t, 1.0)
    gas, cv, cp = cfg.gas, cfg.gas.cv, cfg.gas.cp
    p_c = m_c * gas.R * T_c / cfg.chamber_volume

    mdot_in, T_in = _inflow(cfg, t, m_t_raw, T_t, p_c)
    mdot_out = nozzle_mass_flow(p_c, T_c, ambient_at(cfg, t), gas, cfg.nozzle) * _empty_taper(m_c_raw)
    Qdot = -cfg.hA_wall * (T_c - cfg.T_wall)

    # chamber
    dm_c = mdot_in - mdot_out
    dU_c = mdot_in * cp * T_in - mdot_out * cp * T_c + Qdot
    dT_c = (dU_c - cv * T_c * dm_c) / (max(m_c, 1e-9) * cv)

    # tank
    if cfg.feed_mode == "blowdown":
        dm_t = -mdot_in
        dU_t = -mdot_in * cp * T_t
        dT_t = (dU_t - cv * T_t * dm_t) / (max(m_t, 1e-9) * cv)
    else:
        dm_t = dT_t = 0.0

    return [dm_c, dT_c, dm_t, dT_t,
            mdot_in, mdot_out, mdot_in * cp * T_in, mdot_out * cp * T_c, Qdot]


def simulate(cfg: EngineConfig, n_out=600, rtol=1e-8, atol=1e-10) -> SimResult:
    from .numerics import piecewise_integrate, segment_breaks
    gas = cfg.gas
    m_c0 = cfg.p_chamber_init * cfg.chamber_volume / (gas.R * cfg.T_chamber_init)
    if cfg.feed_mode == "blowdown":
        m_t0 = cfg.tank_p_init * cfg.tank_volume / (gas.R * cfg.tank_T_init)
    else:
        m_t0 = 1.0  # placeholder, unused
    y0 = [m_c0, cfg.T_chamber_init, m_t0, cfg.tank_T_init, 0, 0, 0, 0, 0]

    t_eval = output_times(cfg.t_end, n_out, [cfg.valve_open_time, cfg.valve_close_time], 0.06)
    # Integrate piecewise so the valve open/close discontinuities fall on segment edges.
    breaks = segment_breaks(cfg.t_end, (cfg.valve_open_time, cfg.valve_close_time))
    t, Y = piecewise_integrate(_rhs, y0, breaks, t_eval, (cfg,), rtol, atol,
                               methods=("LSODA", "BDF", "Radau"), n_sub=50)
    m_c, T_c, m_t, T_t, M_in, M_out, E_in, E_out, Q = Y
    m_c, T_c, T_t = np.maximum(m_c, _M_FLOOR), np.maximum(T_c, 1.0), np.maximum(T_t, 1.0)
    if cfg.feed_mode == "blowdown":
        m_t = np.maximum(m_t, _M_FLOOR)

    p_c = m_c * gas.R * T_c / cfg.chamber_volume
    p_t = m_t * gas.R * T_t / cfg.tank_volume if cfg.feed_mode == "blowdown" else np.zeros_like(t)

    # Post-process the quasi-steady nozzle at each output time
    thrust, isp, Me, pe, mdot_out, mdot_in, regime, warns = ([] for _ in range(8))
    pa = np.array([ambient_at(cfg, tk) for tk in t])
    alt = np.array([np.nan if altitude_at(cfg, tk) is None else altitude_at(cfg, tk) for tk in t])
    for k in range(t.size):
        s = solve_nozzle(p_c[k], T_c[k], pa[k], gas, cfg.nozzle)
        thrust.append(s.thrust); isp.append(s.isp); Me.append(s.Me); pe.append(s.pe)
        mdot_out.append(s.mdot); regime.append(s.regime)
        mi, _ = _inflow(cfg, t[k], m_t[k], T_t[k], p_c[k])
        mdot_in.append(mi)
        # report nozzle warnings from the settled part of the burn only (start-up always passes through them)
        settled = cfg.valve_open_time + 0.5 * (cfg.valve_close_time - cfg.valve_open_time) <= t[k] < cfg.valve_close_time
        for w in (s.warnings if settled else []):
            if w[:20] not in [x[:20] for x in warns]:
                warns.append(w)

    return SimResult(cfg, t, m_c, T_c, p_c, m_t, T_t, p_t,
                     np.array(mdot_in), np.array(mdot_out), np.array(thrust), np.array(isp),
                     np.array(Me), np.array(pe), regime, M_in, M_out, E_in, E_out, Q, warns, pa=pa, altitude=alt)


def steady_chamber_pressure(cfg: EngineConfig):
    """
    Analytical steady state for the pump-fed case (choked when pa/p_c <= r1; subsonic venturi otherwise):
      mdot_feed = p_c*At/sqrt(T_feed) * Gamma   ->   p_c = mdot*sqrt(T)/(At*Gamma)
    Used for validation and for mission targets.
    """
    from scipy.optimize import brentq
    from .nozzle import choked_mass_flux_parameter, critical_back_pressure_ratios

    mdot_eff = cfg.mdot_feed * cfg.throttle
    pa = cfg.ambient_pressure
    if mdot_eff <= 0.0:
        return float(pa)
    G = choked_mass_flux_parameter(cfg.gas.gamma, cfg.gas.R)
    p_choked = mdot_eff * np.sqrt(cfg.T_feed) / (cfg.nozzle.At * G)
    if pa <= 0.0:
        return float(p_choked)
    r1, *_ = critical_back_pressure_ratios(cfg.nozzle.expansion_ratio, cfg.gas.gamma)
    if pa / p_choked <= r1:
        return float(p_choked)
    resid = lambda p: nozzle_mass_flow(p, cfg.T_feed, pa, cfg.gas, cfg.nozzle) - mdot_eff
    if resid(pa / r1) <= 0.0:
        return float(p_choked)
    return float(brentq(resid, pa, pa / r1, xtol=1e-12 * max(pa, 1.0), rtol=1e-12))
