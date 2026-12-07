"""
FULL ENGINE model: every component from the propellant tanks to the exhaust.

   fuel tank -> fuel pump -> fuel valve -> COOLING JACKET -> injector \\
                                                                       > CHAMBER -> NOZZLE
   LOX  tank -> LOX  pump -> LOX  valve ----------------> injector  /

Component        Type                 Model
---------------  -------------------  ----------------------------------------------------
Tanks            transient CV         liquid mass depletes: dm/dt = -mdot
Pumps            SSSF                 incompressible: W = mdot*dp/(rho*eta)
Mixing valves    SSSF                 orifice, dp = mdot^2/(2 rho (Cd A)^2); set O/F and throttle
Cooling jacket   SSSF heat exchanger  core/cooling.py (Bartz + wall conduction + Dittus-Boelter)
Injector         SSSF                 orifice
Chamber          transient CV         mass of fuel & oxidizer products + internal energy
Nozzle           SSSF (quasi-steady)  core/nozzle.py

Chamber equations (uniform state, fixed volume V):
   dm_ox/dt = mdot_ox - mdot_noz * m_ox/m
   dm_f /dt = mdot_f  - mdot_noz * m_f /m
   dU   /dt = mdot_in * cp_in * T_flame(O/F_in) - mdot_noz * cp * T
   with  T = U/(m cv),  p = m R T / V,  gas properties from the chamber's own O/F.

Regenerative-cooling energy bookkeeping:
   The wall takes Q_wall out of the hot gas; the fuel carries exactly that heat back in
   through the injector (Q_regen = Q_wall, quasi-steady wall). The two terms cancel in dU/dt,
   so regenerative cooling costs PRESSURE DROP (pump work, lower fuel flow) but not energy.
   With cooling = "none" the fuel bypasses the jacket and the wall floats to the
   adiabatic-wall temperature (it would melt -- that is the point of the comparison).

Film cooling (film_fraction = F > 0):
   F of the fuel is sprayed along the wall and does not burn. The core burns (1-F)*mdot_f with
   all the oxidizer; the film enters the uniform chamber as inert vapour at T_FILM. The wall sees
   a lower effective recovery temperature (core/cooling.py). Cost: cooler chamber gas, lower Isp.

Turbopump (core/turbopump.py):
   Gas generator: extra propellant mdot_gg drawn from the tanks drives the turbine and is dumped.
     Tank equations become dm_ft/dt = -(mdot_f + mdot_gg,f), dm_ot/dt = -(mdot_ox + mdot_gg,o).
   Expander: the turbine pressure ratio PR sits in the fuel line between jacket and injector:
     p_fuel_supply - dp_valve - dp_jacket = PR * (p_c + dp_injector).

Climbing burns (climb = (h_start, h_end) in m): back pressure pa(t) from the standard
atmosphere along a prescribed linear climb (core/atmosphere.py).

Mid-burn throttle (throttle_time, throttle_level): at throttle_time both mixing valves close
from their set opening to throttle_level of it, over one valve stroke time, and stay there
until shutdown. The chamber then empties to a new, lower operating point (a second transient).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import numpy as np
from .numerics import output_times
from scipy.optimize import brentq

from .gas import G0
from .combustion import Propellant
from .nozzle import NozzleGeometry, nozzle_mass_flow, solve_nozzle
from .flow_devices import liquid_line_flow, orifice_K, pump_power
from .cooling import CoolingJacket, solve_jacket, jacket_K, jacket_length, chamber_length, T_FILM
from .turbopump import (Turbopump, gas_generator_flow, turbine_power, expander_line_ratio, cycle_problem,
                        delivered_power)
from .atmosphere import ambient_at, altitude_at, pressure as atm_pressure

_trapz = getattr(np, "trapezoid", None) or np.trapz  # numpy 1.x / 2.x compatible

P_TANK = 3e5   # Pa, propellant tank (pump inlet) pressure
T_INERT = 300.0  # K, temperature assigned to unburnt excess propellant vapour


@dataclass
class FullEngineConfig:
    propellant: Propellant
    nozzle: NozzleGeometry
    chamber_volume: float = 3.3e-3          # m^3
    ambient_pressure: float = 101325.0      # Pa

    # pumps (discharge pressures) -------------------------------------------
    p_fuel_supply: float = 70e5             # Pa
    p_ox_supply: float = 60e5               # Pa
    pump_efficiency: float = 0.65

    # mixing valves: opening 0..1 scales the effective flow area ---------------
    fuel_valve: float = 1.0
    ox_valve: float = 1.0
    valve_cda_fuel: float = 6.0e-5          # m^2 fully open
    valve_cda_ox: float = 1.2e-4            # m^2 fully open
    inj_cda_fuel: float = 5.5e-5            # m^2 injector fuel orifices (Cd*A)
    inj_cda_ox: float = 9.0e-5              # m^2 injector LOX orifices (Cd*A)

    # cooling ------------------------------------------------------------------
    cooling: str = "regen"                  # "regen" | "none"
    jacket: CoolingJacket = field(default_factory=CoolingJacket)
    film_fraction: float = 0.0              # share of the fuel injected as a wall film (0..0.3)

    # turbopump power cycle ---------------------------------------------------------
    turbopump: Turbopump = field(default_factory=Turbopump)

    # tanks ----------------------------------------------------------------------
    m_fuel_tank0: float = 20.0              # kg
    m_ox_tank0: float = 50.0                # kg

    # schedule -------------------------------------------------------------------
    valve_open_time: float = 0.05           # s
    valve_close_time: float = 2.0           # s
    valve_ramp: float = 0.05                # s, valve stroke time
    t_end: float = 2.5                      # s

    # optional prescribed climb (h_start, h_end) [m]; overrides ambient_pressure while it is set
    climb: tuple | None = None

    # optional mid-burn throttle: valves move to throttle_level x their opening at throttle_time [s]
    throttle_time: float | None = None
    throttle_level: float = 1.0

    def __post_init__(self):
        if self.climb:
            self.ambient_pressure = atm_pressure(self.climb[0])
        if self.throttle_time is not None:
            self.throttle_level = float(min(max(self.throttle_level, 0.05), 1.0))

    def full_stroke(self, t, s):
        """True (elementwise) when the valves are fully stroked: at 1 before the throttle step, at the throttled
        opening after it. Opening, throttling, and closing ramps are excluded."""
        t, s = np.asarray(t), np.asarray(s)
        if self.throttle_time is None:
            return s >= 1.0 - 1e-12
        ramp = self.valve_ramp if self.throttle_level < 1.0 - 1e-12 else 0.0
        pre = (t < self.throttle_time) & (s >= 1.0 - 1e-12)
        post = (t >= self.throttle_time + ramp - 1e-12) & (s >= self.throttle_level - 1e-12)
        return pre | post

    @property
    def plateau_stroke(self):
        """Valve stroke during the (final) steady part of the burn."""
        return self.throttle_level if self.throttle_time is not None else 1.0

    # --- derived ---
    @property
    def chamber_len(self):
        return chamber_length(self.nozzle, self.chamber_volume)

    @property
    def L_star(self):
        return self.chamber_volume / self.nozzle.At


# ---------------------------------------------------------------------------
# Component network
# ---------------------------------------------------------------------------
def valve_schedule(cfg: FullEngineConfig, t):
    """0..1 stroke of both main valves versus time (linear ramps, plus the optional throttle step)."""
    r = max(cfg.valve_ramp, 1e-6)
    up = (t - cfg.valve_open_time) / r
    down = (cfg.valve_close_time - t) / r
    s = min(max(min(up, down), 0.0), 1.0)
    if cfg.throttle_time is not None:
        f = min(max((t - cfg.throttle_time) / r, 0.0), 1.0)
        s *= 1.0 + (cfg.throttle_level - 1.0) * f
    return float(s)


def feed_flows(cfg: FullEngineConfig, p_c, stroke, m_ft=None, m_ot=None):
    """Fuel and oxidizer mass flows [kg/s] for chamber pressure p_c and valve stroke."""
    fuel, ox = cfg.propellant.fuel, cfg.propellant.ox
    # oxidizer line: valve + injector
    K_ox = orifice_K(cfg.valve_cda_ox * cfg.ox_valve * stroke) + orifice_K(cfg.inj_cda_ox)
    mo = liquid_line_flow(cfg.p_ox_supply - p_c, ox.rho, K_ox)
    # fuel line: valve + (jacket) + (expander turbine, pressure ratio PR) + injector:
    #   p_supply - dp_valve - dp_jacket = PR*(p_c + dp_inj)  <=>  p_supply - PR*p_c = (K_v + K_j + PR*K_inj) mdot^2/(2 rho)
    PR = expander_line_ratio(cfg)
    K0 = orifice_K(cfg.valve_cda_fuel * cfg.fuel_valve * stroke) + PR * orifice_K(cfg.inj_cda_fuel)
    dp = cfg.p_fuel_supply - PR * p_c
    mf = liquid_line_flow(dp, fuel.rho, K0)
    if cfg.cooling == "regen" and mf > 0.0:
        # jacket friction depends on the flow itself (Reynolds number): solve the line balance exactly
        L = jacket_length(cfg.nozzle, cfg.chamber_len)
        g = lambda m: m - liquid_line_flow(dp, fuel.rho, K0 + jacket_K(cfg.jacket, fuel, L, m))
        mf = brentq(g, 0.0, mf, xtol=1e-12, rtol=1e-12) if g(mf) > 0.0 else mf
    # tanks running dry (smooth cut-off over the last 0.5 %)
    if m_ft is not None:
        mf *= min(max(m_ft / (0.005 * cfg.m_fuel_tank0 + 1e-9), 0.0), 1.0)
    if m_ot is not None:
        mo *= min(max(m_ot / (0.005 * cfg.m_ox_tank0 + 1e-9), 0.0), 1.0)
    return mf, mo


def inflow_state(cfg: FullEngineConfig, mf, mo):
    """
    Enthalpy flux [W] and mixture ratio of the burnt gas entering the chamber.
    Outside the tabulated O/F range the excess propellant is treated as an inert
    gas entering at T_INERT (it cannot burn: there is nothing left to react with).
    """
    prop = cfg.propellant
    if mf + mo <= 0.0:
        return 0.0, 0.5 * (prop.of_min + prop.of_max)
    of = mo / mf if mf > 1e-12 else float("inf")
    m_film = cfg.film_fraction * mf             # wall film: does not burn (see module docstring)
    mfc = mf - m_film                           # fuel that burns in the core
    of_core = mo / mfc if mfc > 1e-12 else float("inf")
    ofc = prop.clip(of_core)
    gas = prop.products(ofc)
    if of_core > prop.of_max:                  # oxidizer-rich beyond table
        m_burn = mfc * (1.0 + ofc)
    elif of_core < prop.of_min:                # fuel-rich beyond table
        m_burn = mo * (1.0 + 1.0 / ofc)
    else:
        m_burn = mfc + mo
    H = (m_burn * gas.cp * prop.flame_temperature(ofc) + (mfc + mo - m_burn) * gas.cp * T_INERT
         + m_film * gas.cp * T_FILM)
    return H, of


def chamber_state(cfg: FullEngineConfig, m_ox, m_f, U):
    prop = cfg.propellant
    m = max(m_ox + m_f, 1e-12)
    of_c = prop.clip(max(m_ox, 0.0) / max(m_f, 1e-12))
    gas = prop.products(of_c)
    T = max(U / (m * gas.cv), 1.0)          # floor guards against solver trial steps with U < 0
    p = m * gas.R * T / cfg.chamber_volume
    return m, of_c, gas, T, p


def _gg_flows(cfg, mf, mo, m_ft, m_ot):
    """Gas-generator draw on the tanks (finite even when the cycle cannot close, so the ODE stays sane)."""
    gf, go = gas_generator_flow(cfg, mf, mo, P_TANK)
    if not (math.isfinite(gf) and math.isfinite(go)):
        return 0.0, 0.0
    # A bipropellant preburner stops if either propellant tank runs dry.
    f_avail = min(max(m_ft / (0.005 * cfg.m_fuel_tank0 + 1e-9), 0.0), 1.0)
    o_avail = min(max(m_ot / (0.005 * cfg.m_ox_tank0 + 1e-9), 0.0), 1.0)
    avail = min(f_avail, o_avail)
    return gf * avail, go * avail


def _rhs(t, y, cfg: FullEngineConfig):
    m_ox, m_f, U, m_ft, m_ot = y[:5]
    m, of_c, gas, T, p = chamber_state(cfg, m_ox, m_f, U)
    mf, mo = feed_flows(cfg, p, valve_schedule(cfg, t), m_ft, m_ot)
    gf, go = _gg_flows(cfg, mf, mo, m_ft, m_ot)
    H_in, _ = inflow_state(cfg, mf, mo)
    mdot_out = nozzle_mass_flow(p, T, ambient_at(cfg, t), gas, cfg.nozzle)
    E_out = mdot_out * gas.cp * T
    return [mo - mdot_out * m_ox / m, mf - mdot_out * m_f / m, H_in - E_out,
            -mf - gf, -mo - go, mf + mo, mdot_out, H_in, E_out, gf + go]


# ---------------------------------------------------------------------------
# Result container
# ---------------------------------------------------------------------------
@dataclass
class FullEngineResult:
    config: FullEngineConfig
    t: np.ndarray
    m_c: np.ndarray
    T_c: np.ndarray
    p_c: np.ndarray
    of_c: np.ndarray          # chamber mixture ratio
    of_in: np.ndarray         # injected mixture ratio
    mdot_f: np.ndarray
    mdot_ox: np.ndarray
    mdot_in: np.ndarray
    mdot_out: np.ndarray
    thrust: np.ndarray
    isp: np.ndarray
    Me: np.ndarray
    pe: np.ndarray
    regime: list
    m_ft: np.ndarray          # fuel tank mass
    m_ot: np.ndarray          # oxidizer tank mass
    stroke: np.ndarray        # valve stroke 0..1
    # cooling jacket histories
    Q_regen: np.ndarray       # W
    T_fuel_inj: np.ndarray    # K fuel temperature at the injector
    T_wg_max: np.ndarray      # K hottest gas-side wall temperature
    dp_jacket: np.ndarray     # Pa
    dp_inj_fuel: np.ndarray   # Pa
    dp_inj_ox: np.ndarray     # Pa
    pump_power: np.ndarray    # W (both pumps)
    jackets: list             # JacketSolution at every output time
    gases: list               # IdealGas in the chamber at every output time
    # cumulative integrals (extra ODE states)
    M_in: np.ndarray
    M_out: np.ndarray
    E_in: np.ndarray
    E_out: np.ndarray
    U: np.ndarray
    warnings: list = field(default_factory=list)
    # ambient, power cycle and film-cooling histories
    pa: np.ndarray | None = None          # Pa back pressure at each output time
    altitude: np.ndarray | None = None    # m (nan unless climbing)
    mdot_gg: np.ndarray | None = None     # kg/s gas-generator flow
    M_gg: np.ndarray | None = None        # kg cumulative gas-generator propellant
    turbine_power: np.ndarray | None = None   # W
    isp_system: np.ndarray | None = None  # s, thrust / (all propellant leaving the tanks * g0)

    kind = "full"

    @property
    def total_impulse(self):
        return float(_trapz(self.thrust, self.t))

    def burn_mask(self):
        """Settled part of the burn: second half of the last constant-valve segment."""
        c = self.config
        start = c.valve_open_time if c.throttle_time is None else c.throttle_time + c.valve_ramp
        t0 = start + 0.5 * (c.valve_close_time - start)
        return (self.t >= t0) & (self.t <= c.valve_close_time - c.valve_ramp)

    def full_burn(self):
        """Instants with the valves fully stroked to their (possibly throttled) opening."""
        return self.config.full_stroke(self.t, self.stroke)

    def steady_index(self):
        idx = np.where(self.burn_mask())[0]
        return int(idx[-1]) if idx.size else int(np.argmax(self.thrust))

    def summary(self):
        k = self.steady_index()
        c = self.config
        return {"Model": "Full engine", "Propellant": c.propellant.name, "Cooling": c.cooling,
                "ε": c.nozzle.expansion_ratio, "d_t [mm]": c.nozzle.throat_diameter * 1000,
                "pa [bar]": c.ambient_pressure / 1e5, "O/F": self.of_in[k],
                "p_c [bar]": self.p_c[k] / 1e5, "T_c [K]": self.T_c[k],
                "Thrust [kN]": self.thrust[k] / 1e3, "Isp [s]": self.isp[k],
                "Impulse [N·s]": self.total_impulse, "Propellant used [kg]": self.total_propellant(),
                "Max wall T [K]": self.T_wg_max[self.full_burn()].max() if self.full_burn().any() else self.T_wg_max.max(), "Fuel at injector [K]": self.T_fuel_inj[k],
                "Heat to fuel [kW]": self.Q_regen[k] / 1e3, "Pump power [kW]": self.pump_power[k] / 1e3,
                "Film fraction [%]": 100 * c.film_fraction, "Power cycle": c.turbopump.cycle,
                "Turbine power [kW]": self.turbine_power[k] / 1e3,
                "Power margin [kW]": (delivered_power(c, self.turbine_power[k]) - self.pump_power[k]) / 1e3
                if c.turbopump.active else None,
                "GG flow [kg/s]": self.mdot_gg[k], "System Isp [s]": self.isp_system[k]}

    def total_propellant(self):
        """All propellant that left the tanks: chamber feed plus gas-generator flow [kg]."""
        return float(self.M_in[-1] + self.M_gg[-1])


# ---------------------------------------------------------------------------
# Transient simulation
# ---------------------------------------------------------------------------
def simulate_engine(cfg: FullEngineConfig, n_out=400, rtol=1e-7, atol=1e-9) -> FullEngineResult:
    prop = cfg.propellant
    gas0 = prop.products(0.5 * (prop.of_min + prop.of_max))
    of0 = prop.clip(0.5 * (prop.of_min + prop.of_max))
    p_init = max(cfg.ambient_pressure, 2000.0)
    m0 = p_init * cfg.chamber_volume / (gas0.R * 300.0)
    y0 = [m0 * of0 / (1 + of0), m0 / (1 + of0), m0 * gas0.cv * 300.0,
          cfg.m_fuel_tank0, cfg.m_ox_tank0, 0.0, 0.0, 0.0, 0.0, 0.0]

    from .numerics import piecewise_integrate, segment_breaks
    events = [cfg.valve_open_time, cfg.valve_close_time - cfg.valve_ramp]
    corners = [cfg.valve_open_time, cfg.valve_open_time + cfg.valve_ramp,
               cfg.valve_close_time - cfg.valve_ramp, cfg.valve_close_time]
    if cfg.throttle_time is not None:
        events.append(cfg.throttle_time)
        corners += [cfg.throttle_time, cfg.throttle_time + cfg.valve_ramp]
    t_eval = output_times(cfg.t_end, n_out, events, cfg.valve_ramp + 0.06)
    breaks = segment_breaks(cfg.t_end, corners)
    t, Y = piecewise_integrate(_rhs, y0, breaks, t_eval, (cfg,), rtol, atol,
                               methods=("BDF", "Radau", "LSODA"), n_sub=40)
    m_ox, m_f, U, m_ft, m_ot, M_in, M_out, E_in, E_out, M_gg = Y

    n = t.size
    arr = lambda: np.zeros(n)
    m_c, T_c, p_c, of_c, of_in = arr(), arr(), arr(), arr(), arr()
    mdf, mdo, mdout, thrust, isp, Me, pe = arr(), arr(), arr(), arr(), arr(), arr(), arr()
    stroke, Q, T_inj, Twg, dpj, dpif, dpio, Wp = arr(), arr(), arr(), arr(), arr(), arr(), arr(), arr()
    pa, alt, mgg, Wt, isp_sys = arr(), arr(), arr(), arr(), arr()
    problem = cycle_problem(cfg)
    regime, jackets, gases, warns = [], [], [], []
    fuel, ox = prop.fuel, prop.ox
    L_c = cfg.chamber_len
    twg_burn = 0.0

    def warn(msg):
        if msg[:24] not in [w[:24] for w in warns]:
            warns.append(msg)

    for k in range(n):
        m, ofc, gas, T, p = chamber_state(cfg, m_ox[k], m_f[k], U[k])
        s = valve_schedule(cfg, t[k])
        mf, mo = feed_flows(cfg, p, s, m_ft[k], m_ot[k])
        _, ofi = inflow_state(cfg, mf, mo)
        pa[k] = ambient_at(cfg, t[k])
        h = altitude_at(cfg, t[k])
        alt[k] = np.nan if h is None else h
        ns = solve_nozzle(p, T, pa[k], gas, cfg.nozzle)
        js = solve_jacket(cfg.nozzle, L_c, cfg.jacket, fuel, gas, p, T, mf,
                          flowing=ns.mdot > 0 and mf + mo > 0, cooled=cfg.cooling == "regen",
                          film_fraction=cfg.film_fraction)
        m_c[k], T_c[k], p_c[k], of_c[k] = m, T, p, ofc
        of_in[k] = ofi if (math.isfinite(ofi) and mf + mo > 1e-9) else np.nan
        mdf[k], mdo[k], mdout[k] = mf, mo, ns.mdot
        thrust[k], isp[k], Me[k], pe[k] = ns.thrust, ns.isp, ns.Me, ns.pe
        stroke[k] = s
        Q[k], T_inj[k], Twg[k] = js.Q_total, js.T_out, js.T_wg.max()
        dpj[k] = js.dp if cfg.cooling == "regen" else 0.0
        dpif[k] = mf ** 2 / (2 * fuel.rho * cfg.inj_cda_fuel ** 2)
        dpio[k] = mo ** 2 / (2 * ox.rho * cfg.inj_cda_ox ** 2)
        gf_true, go_true = gas_generator_flow(cfg, mf, mo, P_TANK)
        gf, go = _gg_flows(cfg, mf, mo, m_ft[k], m_ot[k])
        gg_ok = math.isfinite(gf_true) and math.isfinite(go_true)
        mgg[k] = gf + go if gg_ok else math.inf
        Wp[k] = (pump_power(mf + gf, P_TANK, cfg.p_fuel_supply, fuel.rho, cfg.pump_efficiency)
                 + pump_power(mo + go, P_TANK, cfg.p_ox_supply, ox.rho, cfg.pump_efficiency))
        Wt[k] = turbine_power(cfg, mf, gf, go, js.T_out)
        if not gg_ok:
            isp_sys[k] = 0.0
        elif ns.mdot + mgg[k] > 0:
            isp_sys[k] = ns.thrust / ((ns.mdot + mgg[k]) * G0)
        else:
            isp_sys[k] = 0.0
        regime.append(ns.regime); jackets.append(js); gases.append(gas)

        burning = bool(cfg.full_stroke(t[k], s)) and mf + mo > 0
        if burning:
            for w in ns.warnings:
                warn(w)
            twg_burn = max(twg_burn, Twg[k])
            if Twg[k] > cfg.jacket.T_wall_limit:
                warn("Wall over-temperature: ")
            if cfg.cooling == "regen" and js.T_out > fuel.T_limit:
                warn(f"Coolant over-temperature: fuel leaves the jacket above {fuel.T_limit:.0f} K "
                     f"({fuel.limit_reason}).")
            if math.isfinite(ofi) and not (prop.of_min <= ofi <= prop.of_max):
                warn(f"Mixture ratio outside the combustion table ({prop.of_min:.1f}–{prop.of_max:.1f}); "
                     "excess propellant treated as inert.")
            if min(dpif[k], dpio[k]) < 0.15 * p:
                warn("Injector pressure drop below 15% of chamber pressure: risk of feed-coupled "
                     "combustion instability (chugging).")
            if cfg.turbopump.cycle == "gas_generator" and not math.isfinite(gf_true):
                warn("Gas generator cannot close the power balance: each kg of turbine gas yields less work than "
                     "it costs to pump. Raise the turbine pressure ratio or inlet temperature.")
            elif cfg.turbopump.cycle == "expander" and problem is None and delivered_power(cfg, Wt[k]) < Wp[k]:
                warn("Power balance does not close: ")
        if m_ft[k] < 0.005 * cfg.m_fuel_tank0 and s > 0:
            warn("Fuel tank ran dry before shutdown.")
        if m_ot[k] < 0.005 * cfg.m_ox_tank0 and s > 0:
            warn("Oxidizer tank ran dry before shutdown.")
    warns = [w + (f"gas-side wall reaches {twg_burn:.0f} K at the hottest station, above the "
                  f"{cfg.jacket.T_wall_limit:.0f} K limit of {cfg.jacket.material}."
                  + ("" if cfg.cooling == "regen" else " There is no cooling jacket."))
             if w.startswith("Wall over") else w for w in warns]
    burn = cfg.full_stroke(t, stroke)
    if burn.any() and cfg.turbopump.cycle == "expander":
        short = float(np.max((Wp - delivered_power(cfg, Wt))[burn]))
        warns = [w + (f"the turbine falls up to {short/1e3:.1f} kW short of the {Wp[burn].max()/1e3:.1f} kW the pumps "
                      "need, so a real engine could not hold these pump pressures. Raise the turbine pressure "
                      "ratio or efficiency, or pick up more heat in the jacket (larger L*, i.e. a longer chamber "
                      "with more wall area).")
                 if w.startswith("Power balance does") else w for w in warns]
    if problem:
        warns.append(problem)
    if cfg.cooling == "regen" and not cfg.jacket.fits(cfg.nozzle.throat_diameter):
        warns.append("Cooling channels do not fit around the throat: reduce channel count or width.")

    return FullEngineResult(cfg, t, m_c, T_c, p_c, of_c, of_in, mdf, mdo, mdf + mdo, mdout, thrust, isp, Me, pe,
                            regime, m_ft, m_ot, stroke, Q, T_inj, Twg, dpj, dpif, dpio, Wp, jackets, gases,
                            M_in, M_out, E_in, E_out, U, warns, pa=pa, altitude=alt, mdot_gg=mgg, M_gg=M_gg,
                            turbine_power=Wt, isp_system=isp_sys)


# ---------------------------------------------------------------------------
# Steady operating point (no ODE) -- used for validation, sweeps and missions
# ---------------------------------------------------------------------------
def steady_operating_point(cfg: FullEngineConfig, pa: float | None = None, stroke: float = 1.0):
    """
    Solves  mdot_f(p_c) + mdot_ox(p_c) = mdot_nozzle(p_c)   for p_c (valves held at `stroke`).
    `pa` overrides the back pressure (default: the configured / launch ambient pressure).
    Returns dict with p_c, O/F, flows, T_c, nozzle and jacket solutions; None if the engine cannot run.
    """
    prop = cfg.propellant
    pa = cfg.ambient_pressure if pa is None else pa

    def state(p):
        mf, mo = feed_flows(cfg, p, stroke)
        H, of = inflow_state(cfg, mf, mo)
        ofc = prop.clip(of)
        gas = prop.products(ofc)
        T = H / ((mf + mo) * gas.cp) if mf + mo > 0 else 300.0
        return mf, mo, of, gas, T

    def resid(p):
        mf, mo, of, gas, T = state(p)
        return mf + mo - nozzle_mass_flow(p, T, pa, gas, cfg.nozzle)

    PR = expander_line_ratio(cfg)
    lo, hi = max(pa * (1 + 1e-9), 1e3), max(cfg.p_fuel_supply / PR, cfg.p_ox_supply) - 1.0
    if hi <= lo:
        return None
    if resid(lo) <= 0 or resid(hi) >= 0:
        return None
    p = brentq(resid, lo, hi, xtol=1.0)
    mf, mo, of, gas, T = state(p)
    ns = solve_nozzle(p, T, pa, gas, cfg.nozzle)
    js = solve_jacket(cfg.nozzle, cfg.chamber_len, cfg.jacket, prop.fuel, gas, p, T, mf,
                      flowing=True, cooled=cfg.cooling == "regen", film_fraction=cfg.film_fraction)
    gf, go = gas_generator_flow(cfg, mf, mo, P_TANK)
    fuel, ox = prop.fuel, prop.ox
    gg_ok = math.isfinite(gf)
    W_p = (pump_power(mf + (gf if gg_ok else 0.0), P_TANK, cfg.p_fuel_supply, fuel.rho, cfg.pump_efficiency)
           + pump_power(mo + (go if gg_ok else 0.0), P_TANK, cfg.p_ox_supply, ox.rho, cfg.pump_efficiency))
    W_t = turbine_power(cfg, mf, gf if gg_ok else 0.0, go if gg_ok else 0.0, js.T_out)
    m_gg = gf + go if gg_ok else math.inf
    isp_sys = ns.thrust / ((ns.mdot + m_gg) * G0) if gg_ok and ns.mdot + m_gg > 0 else (ns.isp if m_gg == 0 else 0.0)
    return {"p_c": p, "of": of, "mdot_f": mf, "mdot_ox": mo, "T_c": T, "gas": gas, "nozzle": ns, "jacket": js,
            "pump_power": W_p, "turbine_power": W_t, "mdot_gg": m_gg, "isp_system": isp_sys}
