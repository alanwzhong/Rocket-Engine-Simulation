"""
Run-level performance metrics used by Comparison Mode (Section 3.5 of the brief).

Works for both result types (Basic Lab SimResult and Full Engine FullEngineResult), so runs from
either lab can be compared side by side. No Streamlit imports.

Energy quantities (time integrals over the whole run):
  * Enthalpy into the nozzle   ∫H_out dt   (H = ṁ·cp·T, from the ODE's extra states; over a whole run it equals
                                            the enthalpy into the chamber, since the chamber ends empty)
  * Jet kinetic energy         ∫½·ṁ·Ve² dt, with Ve from the exit Mach number:
        Ve² = 2·cp·T0·(1 − T_e/T0),  T0/T_e = 1 + (γ−1)/2·Me²   (T0 is conserved across a normal shock)
  * Nozzle conversion efficiency = jet kinetic energy ÷ enthalpy into the nozzle
  * Pump work (Full Engine)      ∫W_pump dt
  * Heat lost through the wall (Basic Lab with hA > 0); regenerative heat is returned to the chamber
"""
from __future__ import annotations

import numpy as np

from .gas import G0

_trapz = getattr(np, "trapezoid", None) or np.trapz  # numpy 1.x / 2.x compatible


def _gas_at(res, k):
    return res.gases[k] if getattr(res, "kind", "") == "full" else res.config.gas


def jet_power(res) -> np.ndarray:
    """Jet kinetic power ½·ṁ·Ve² [W] at every output time."""
    out = np.zeros(res.t.size)
    for k in range(res.t.size):
        if res.mdot_out[k] <= 0.0 or res.Me[k] <= 0.0:
            continue
        g = _gas_at(res, k)
        ve2 = 2.0 * g.cp * res.T_c[k] * (1.0 - 1.0 / (1.0 + 0.5 * (g.gamma - 1.0) * res.Me[k] ** 2))
        out[k] = 0.5 * res.mdot_out[k] * ve2
    return out


def propellant_used(res) -> np.ndarray:
    """
    Cumulative propellant mass that left the tanks [kg] at every output time: what reached the chamber,
    plus (full engine, gas-generator cycle) what was burnt in the gas generator and dumped.
    """
    gg = getattr(res, "M_gg", None)
    return res.M_in if gg is None else res.M_in + gg


def end_of_burn_index(res) -> int:
    """Last output time before the valves start to close: the most settled point of the transient run."""
    if getattr(res, "kind", "") == "full":
        return res.steady_index()
    c = res.config
    idx = np.where((res.t >= c.valve_open_time) & (res.t < c.valve_close_time))[0]
    return int(idx[-1]) if idx.size else int(np.argmax(res.thrust))


def steady_prediction(res):
    """
    What steady-flow (SSSF) analysis alone predicts for this run's settings, with no transient chamber.
      Basic, pump-fed:  ṁ_in = ṁ_nozzle  ->  p_c = ṁ·√T0 / (At·Γ),  T_c = T_feed  (adiabatic chamber)
      Full engine:      algebraic flow balance through pumps, valves, jacket, injector and nozzle
    Returns None when the system has no steady state (blowdown: the tank pressure keeps falling).
    """
    from .nozzle import solve_nozzle
    c = res.config
    # back pressure at the comparison instant (differs from launch when the run climbs)
    pa = float(res.pa[end_of_burn_index(res)]) if getattr(res, "pa", None) is not None else c.ambient_pressure
    at = f" at {pa/1e5:.3f} bar back pressure" if getattr(c, "climb", None) else ""
    if getattr(res, "kind", "") == "full":
        from .engine import steady_operating_point
        op = steady_operating_point(c, pa=pa, stroke=float(res.stroke[end_of_burn_index(res)]))
        if op is None:
            return None
        return {"p_c": op["p_c"], "T_c": op["T_c"], "thrust": op["nozzle"].thrust, "isp": op["nozzle"].isp,
                "mdot": op["mdot_f"] + op["mdot_ox"],
                "note": "algebraic flow balance (valves " + ("fully open" if c.throttle_time is None else
                                                             f"at {100*c.throttle_level:.0f}% after the throttle step")
                        + ")" + at}
    if c.feed_mode != "pump":
        return None
    from .transient import steady_chamber_pressure
    p = float(steady_chamber_pressure(c))
    s = solve_nozzle(p, c.T_feed, pa, c.gas, c.nozzle)
    return {"p_c": p, "T_c": c.T_feed, "thrust": s.thrust, "isp": s.isp, "mdot": c.mdot_feed * c.throttle,
            "note": "ṁ in = ṁ out, adiabatic chamber" + (" (ignores the wall heat loss)" if c.hA_wall > 0 else "") + at}


def settling_time(res, p_target, tol=0.01):
    """Time after the valves open until p_c first comes within tol of p_target (None if it never does)."""
    c = res.config
    ok = np.where((res.t >= c.valve_open_time) & (np.abs(res.p_c - p_target) <= tol * p_target))[0]
    return float(res.t[ok[0]] - c.valve_open_time) if ok.size else None


def steady_vs_transient(res):
    """Table rows comparing the steady-flow prediction with the transient run at the end of the burn."""
    sp = steady_prediction(res)
    if sp is None:
        return None, []
    k = end_of_burn_index(res)
    tr = {"p_c": res.p_c[k], "T_c": res.T_c[k], "thrust": res.thrust[k], "isp": res.isp[k], "mdot": res.mdot_out[k]}
    spec = [("Chamber pressure [bar]", "p_c", 1e-5), ("Chamber temperature [K]", "T_c", 1.0),
            ("Mass flow through nozzle [kg/s]", "mdot", 1.0), ("Thrust [kN]", "thrust", 1e-3), ("Isp [s]", "isp", 1.0)]
    rows = [{"Quantity": name, "Steady-flow prediction": sp[key] * f, "Transient, end of burn": float(tr[key]) * f,
             "Difference [%]": 100 * (float(tr[key]) - sp[key]) / sp[key] if sp[key] else None}
            for name, key, f in spec]
    return sp, rows


def energy_balance(res) -> dict:
    """
    Chamber first law integrated over the whole run (Basic Lab), all in kJ:
      ΔU_chamber = ∫ṁ_in·h_in dt − ∫ṁ_out·h_c dt + ∫Q̇ dt
    The integrals come from extra ODE states, so the balance closes to solver precision.
    """
    c = res.config
    g = c.gas
    U = res.m_c * g.cv * res.T_c
    E_in, E_noz, Q = float(res.E_in[-1]), float(res.E_out[-1]), float(res.Q[-1])
    dU = float(U[-1] - U[0])
    E_jet = float(_trapz(jet_power(res), res.t))
    residual = dU - (E_in - E_noz + Q)
    return {"Enthalpy into chamber": E_in / 1e3, "Enthalpy into nozzle": E_noz / 1e3,
            "Heat lost through wall": max(-Q, 0.0) / 1e3, "Change in chamber energy ΔU": dU / 1e3,
            "Jet kinetic energy (work output)": E_jet / 1e3, "Leaves as hot exhaust": (E_noz - E_jet) / 1e3,
            "residual": residual / 1e3, "relative residual": abs(residual) / max(E_in, 1e-12)}


def comparison_metrics(res) -> dict:
    """One row of numbers per run for the Comparison Mode table. None = not applicable to this run."""
    c = res.config
    full = getattr(res, "kind", "") == "full"
    P_jet = jet_power(res)
    E_jet = float(_trapz(P_jet, res.t))
    E_noz = float(res.E_out[-1])
    used = float(propellant_used(res)[-1])
    I = res.total_impulse
    burn = res.thrust > 0.05 * max(res.thrust.max(), 1e-9)
    t_burn = float(_trapz(burn.astype(float), res.t))

    row = {
        "Model": "Full engine" if full else "Basic lab",
        "Propellant / gas": c.propellant.name if full else c.gas.name,
        # pressure and temperature
        "Peak chamber pressure [bar]": float(res.p_c.max()) / 1e5,
        "Peak chamber temperature [K]": float(res.T_c.max()),
        "Ambient pressure [bar]": (f"{res.pa.max()/1e5:.3f} → {res.pa.min()/1e5:.3f} (climb)"
                                   if getattr(c, "climb", None) else c.ambient_pressure / 1e5),
        # mass and volume
        "Chamber volume [L]": c.chamber_volume * 1000,
        "Peak gas mass in chamber [g]": float(res.m_c.max()) * 1000,
        "Propellant used [kg]": used,
        "Tank volume [L]": None,
        # performance
        "Peak thrust [kN]": float(res.thrust.max()) / 1e3,
        "Burn time above 5% thrust [s]": t_burn,
        "Total impulse [kN·s]": I / 1e3,
        "Average Isp = I ÷ (m·g0) [s]": I / (used * G0) if used > 0 else None,
        # energy transfer and work
        "Enthalpy into nozzle [MJ]": E_noz / 1e6,
        "Jet kinetic energy (work output) [MJ]": E_jet / 1e6,
        "Peak jet power [MW]": float(P_jet.max()) / 1e6,
        "Nozzle conversion efficiency [%]": 100 * E_jet / E_noz if E_noz > 0 else None,
        "Pump work [MJ]": None,
        "Turbine work [MJ]": None,
        "Gas-generator propellant [kg]": None,
        "Heat lost through wall [kJ]": None,
        "Heat recycled by cooling jacket [MJ]": None,
        "Film-cooling fraction [%]": None,
    }
    if full:
        fuel, ox = c.propellant.fuel, c.propellant.ox
        row["Tank volume [L]"] = 1000 * (c.m_fuel_tank0 / fuel.rho + c.m_ox_tank0 / ox.rho)
        row["Pump work [MJ]"] = float(_trapz(res.pump_power, res.t)) / 1e6
        row["Heat recycled by cooling jacket [MJ]"] = float(_trapz(res.Q_regen, res.t)) / 1e6
        row["Film-cooling fraction [%]"] = 100 * c.film_fraction
        if c.turbopump.active:
            row["Turbine work [MJ]"] = float(_trapz(res.turbine_power, res.t)) / 1e6
            row["Gas-generator propellant [kg]"] = float(res.M_gg[-1])
    else:
        if c.feed_mode == "blowdown":
            row["Tank volume [L]"] = c.tank_volume * 1000
        row["Heat lost through wall [kJ]"] = max(-float(res.Q[-1]), 0.0) / 1e3
    return row


def engine_energy_balance(res) -> dict:
    """
    Full Engine first law over the whole run, all in MJ.
      Chamber (transient CV):  ΔU_c = ∫H_in dt − ∫H_out dt
        H_in already contains the regenerative heat returned by the fuel, which equals the heat the wall
        took from the gas, so the jacket cancels out of the chamber balance.
      Nozzle (SSSF, adiabatic): ∫H_out dt = jet kinetic energy + enthalpy left in the exhaust
      Shaft: pump work (and the turbine work that supplies it when a power cycle is selected)
    """
    E_in, E_out = float(res.E_in[-1]), float(res.E_out[-1])
    dU = float(res.U[-1] - res.U[0])
    E_jet = float(_trapz(jet_power(res), res.t))
    residual = dU - (E_in - E_out)
    c = res.config
    out = {"Enthalpy into chamber": E_in / 1e6, "Enthalpy into nozzle": E_out / 1e6,
           "Change in chamber energy ΔU": dU / 1e6,
           "Jet kinetic energy (work output)": E_jet / 1e6, "Leaves as hot exhaust": (E_out - E_jet) / 1e6,
           "Heat recycled wall → fuel": float(_trapz(res.Q_regen, res.t)) / 1e6,
           "Pump work": float(_trapz(res.pump_power, res.t)) / 1e6,
           "residual": residual / 1e6, "relative residual": abs(residual) / max(E_in, 1e-12)}
    if c.turbopump.active:
        out["Turbine work"] = float(_trapz(res.turbine_power, res.t)) / 1e6
    return out
