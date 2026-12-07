"""
TURBOPUMP power balance -- what has to drive the pumps.

The pumps raise the propellants from tank pressure to the discharge pressures set in the
sidebar. A turbine on the same shaft must supply that shaft power. Two classic cycles:

  Gas generator (open cycle)
     A small extra flow of fuel + oxidizer is burnt fuel-rich in a gas generator (GG), at a
     turbine-inlet temperature low enough for uncooled blades, expanded through the turbine
     and dumped overboard. Shaft power balance (bearings/gears pass eta_m of the turbine power;
     both pumps also pump the GG propellant):
        eta_m * mdot_gg * w_t = (mdot_f + x_f*mdot_gg) * w_pf + (mdot_ox + x_o*mdot_gg) * w_po
     -> mdot_gg = (mdot_f*w_pf + mdot_ox*w_po) / (eta_m*w_t - x_f*w_pf - x_o*w_po)
     The dumped GG flow produces (almost) no thrust, so it lowers the SYSTEM Isp:
        Isp_sys = F / ((mdot_main + mdot_gg) * g0)

  Expander (closed cycle)
     The fuel, heated in the regenerative cooling jacket, expands through the turbine on its
     way to the injector. Turbine power is limited by how much heat the jacket picks up:
        W_t = eta_t * mdot_f * cp_v * T_jacket_out * (1 - PR^(-(g-1)/g))
     The turbine pressure ratio PR sits in the fuel line, so the fuel pump must deliver
     PR times the injector inlet pressure. The cycle closes when eta_m * W_t >= W_pump.

Turbine specific work (SSSF, adiabatic, ideal gas, isentropic efficiency eta_t):
     w_t = eta_t * cp * T_in * (1 - PR^(-(g-1)/g))
Pump specific work (SSSF, incompressible):  w_p = (p_out - p_tank) / (rho * eta_p)

ASSUMPTIONS
-----------
* Steady power balance at every instant: no shaft inertia or speed dynamics. The pump
  discharge pressures stay as set; the balance tells you whether a real turbine could hold them.
* Drive gases are calorically perfect ideal gases with representative properties
  (DRIVE_GASES below; order-of-magnitude values for fuel-rich GG products and fuel vapour).
* Expander: for the turbine the jacket-heated fuel is treated as an ideal-gas vapour; for the
  line hydraulics it is still the constant-density liquid of the rest of the model.
* GG exhaust thrust and the GG's own plumbing losses are neglected.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

CYCLES = {
    "none": "None (pump pressures set directly)",
    "gas_generator": "Gas generator (open cycle)",
    "expander": "Expander (closed cycle)",
}

# Representative drive-gas properties per propellant combination.
#   gg_of   : GG mixture ratio (fuel-rich), gg_cp [J/kg K], gg_gamma : GG products near 900 K
#   vap_cp, vap_gamma : fuel vapour leaving the jacket (expander); None = expander not feasible
DRIVE_GASES = {
    "LOX / RP-1 (kerosene)": dict(gg_of=0.35, gg_cp=2800.0, gg_gamma=1.14, vap_cp=None, vap_gamma=None,
                                  no_expander="kerosene cokes before it gets hot enough to drive a turbine"),
    "LOX / Methane":         dict(gg_of=0.30, gg_cp=2700.0, gg_gamma=1.22, vap_cp=2600.0, vap_gamma=1.30),
    "LOX / Hydrogen":        dict(gg_of=0.90, gg_cp=8000.0, gg_gamma=1.38, vap_cp=14300.0, vap_gamma=1.40),
}


@dataclass(frozen=True)
class Turbopump:
    cycle: str = "none"              # key of CYCLES
    turbine_efficiency: float = 0.60
    pressure_ratio: float = 20.0     # turbine inlet / outlet pressure
    T_inlet: float = 900.0           # K, gas-generator turbine inlet temperature
    mechanical_efficiency: float = 0.95   # shaft power reaching the pumps / turbine power

    @property
    def active(self):
        return self.cycle != "none"


def turbine_specific_work(cp, gamma, T_in, pressure_ratio, efficiency):
    """w_t [J/kg] for an adiabatic ideal-gas turbine."""
    if pressure_ratio <= 1.0 or T_in <= 0.0:
        return 0.0
    return efficiency * cp * T_in * (1.0 - pressure_ratio ** (-(gamma - 1.0) / gamma))


def pump_specific_work(p_in, p_out, rho, efficiency):
    """w_p [J/kg] for an incompressible pump."""
    return max(p_out - p_in, 0.0) / (rho * max(efficiency, 1e-6))


def expander_line_ratio(cfg):
    """Pressure ratio the fuel line must carry in addition to the injector (1 unless expander)."""
    tp = getattr(cfg, "turbopump", None)
    return tp.pressure_ratio if tp is not None and tp.cycle == "expander" else 1.0


def gas_generator_flow(cfg, mf, mo, p_tank):
    """
    GG propellant flows (fuel, oxidizer) [kg/s] that power both pumps; (0, 0) unless the cycle is GG.
    Returns (inf, inf) when the turbine cannot produce more power per kg than it costs to pump that kg.
    """
    tp = getattr(cfg, "turbopump", None)
    if tp is None or tp.cycle != "gas_generator" or mf + mo <= 0.0:
        return 0.0, 0.0
    d = DRIVE_GASES[cfg.propellant.name]
    fuel, ox = cfg.propellant.fuel, cfg.propellant.ox
    w_pf = pump_specific_work(p_tank, cfg.p_fuel_supply, fuel.rho, cfg.pump_efficiency)
    w_po = pump_specific_work(p_tank, cfg.p_ox_supply, ox.rho, cfg.pump_efficiency)
    w_t = turbine_specific_work(d["gg_cp"], d["gg_gamma"], tp.T_inlet, tp.pressure_ratio, tp.turbine_efficiency)
    x_o = d["gg_of"] / (1.0 + d["gg_of"])
    x_f = 1.0 - x_o
    denom = tp.mechanical_efficiency * w_t - x_f * w_pf - x_o * w_po
    if denom <= 0.0:
        return math.inf, math.inf
    m_gg = (mf * w_pf + mo * w_po) / denom
    return x_f * m_gg, x_o * m_gg


def turbine_power(cfg, mf_main, mf_gg, mo_gg, T_fuel_out):
    """Turbine shaft power [W] at one instant."""
    tp = getattr(cfg, "turbopump", None)
    if tp is None or not tp.active:
        return 0.0
    d = DRIVE_GASES[cfg.propellant.name]
    if tp.cycle == "gas_generator":
        if not (math.isfinite(mf_gg) and math.isfinite(mo_gg)) or mf_gg <= 0.0 or mo_gg <= 0.0:
            return 0.0
        m = mf_gg + mo_gg
        return m * turbine_specific_work(d["gg_cp"], d["gg_gamma"], tp.T_inlet, tp.pressure_ratio,
                                         tp.turbine_efficiency)
    # expander: only heated fuel can drive the turbine
    if d["vap_cp"] is None or cfg.cooling != "regen":
        return 0.0
    return mf_main * turbine_specific_work(d["vap_cp"], d["vap_gamma"], T_fuel_out, tp.pressure_ratio,
                                           tp.turbine_efficiency)


def delivered_power(cfg, W_turbine):
    """Shaft power that reaches the pumps [W]: turbine power times the mechanical efficiency."""
    tp = getattr(cfg, "turbopump", None)
    return 0.0 if tp is None else tp.mechanical_efficiency * W_turbine


def cycle_problem(cfg):
    """Reason the chosen cycle cannot work with this configuration, or None."""
    tp = getattr(cfg, "turbopump", None)
    if tp is None or tp.cycle != "expander":
        return None
    d = DRIVE_GASES[cfg.propellant.name]
    if d["vap_cp"] is None:
        return f"An expander cycle is not possible with {cfg.propellant.name}: {d['no_expander']}."
    if cfg.cooling != "regen":
        return "An expander cycle needs regenerative cooling: the jacket is what heats the fuel for the turbine."
    return None
