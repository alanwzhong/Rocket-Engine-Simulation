"""
Parameter sweeps for the Full Engine: vary one input, record how the engine responds.

Each point is the STEADY operating point (algebraic flow balance through pumps, valves, jacket,
injector and nozzle; no ODE), so a 20-point sweep takes well under a second. Optionally every
point is also run through the transient simulation, which adds the start-up rise time and the
whole-burn numbers (total impulse, average Isp) that steady analysis cannot give.

No Streamlit imports: the app's Sweep page and tools/ scripts both use this.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Callable

import numpy as np

from .atmosphere import pressure as atm_pressure
from .engine import FullEngineConfig, steady_operating_point, simulate_engine
from .gas import G0


@dataclass(frozen=True)
class SweepParam:
    label: str
    lo: float               # default range
    hi: float
    apply: Callable         # (cfg, value) -> new cfg
    current: Callable       # cfg -> current value (in the same units as the label)
    integer: bool = False


def _nozzle(cfg, keep_lstar=True, **kw):
    geom = replace(cfg.nozzle, **kw)
    vol = cfg.L_star * geom.At if keep_lstar else cfg.chamber_volume
    return replace(cfg, nozzle=geom, chamber_volume=vol)


PARAMS = {p.label: p for p in [
    SweepParam("LOX mixing valve opening [%]", 30, 100, lambda c, v: replace(c, ox_valve=v / 100),
               lambda c: 100 * c.ox_valve),
    SweepParam("Fuel mixing valve opening [%]", 30, 100, lambda c, v: replace(c, fuel_valve=v / 100),
               lambda c: 100 * c.fuel_valve),
    SweepParam("Fuel pump discharge pressure [bar]", 40, 200, lambda c, v: replace(c, p_fuel_supply=v * 1e5),
               lambda c: c.p_fuel_supply / 1e5),
    SweepParam("LOX pump discharge pressure [bar]", 40, 200, lambda c, v: replace(c, p_ox_supply=v * 1e5),
               lambda c: c.p_ox_supply / 1e5),
    SweepParam("Expansion ratio Ae/At", 2, 60, lambda c, v: _nozzle(c, expansion_ratio=v),
               lambda c: c.nozzle.expansion_ratio),
    SweepParam("Throat diameter [mm] (L* kept)", 30, 120, lambda c, v: _nozzle(c, throat_diameter=v / 1000),
               lambda c: 1000 * c.nozzle.throat_diameter),
    SweepParam("Nozzle half-angle [deg]", 8, 30, lambda c, v: _nozzle(c, half_angle_div_deg=v),
               lambda c: c.nozzle.half_angle_div_deg),
    SweepParam("Characteristic length L* [m]", 0.5, 3.0,
               lambda c, v: replace(c, chamber_volume=v * c.nozzle.At), lambda c: c.L_star),
    SweepParam("Number of cooling channels", 40, 200, lambda c, v: replace(c, jacket=replace(c.jacket, n_channels=int(v))),
               lambda c: c.jacket.n_channels, integer=True),
    SweepParam("Channel height [mm]", 1.0, 6.0,
               lambda c, v: replace(c, jacket=replace(c.jacket, channel_height=v / 1000)),
               lambda c: 1000 * c.jacket.channel_height),
    SweepParam("Channel width [mm]", 0.6, 3.0,
               lambda c, v: replace(c, jacket=replace(c.jacket, channel_width=v / 1000)),
               lambda c: 1000 * c.jacket.channel_width),
    SweepParam("Wall thickness [mm]", 0.4, 3.0,
               lambda c, v: replace(c, jacket=replace(c.jacket, wall_thickness=v / 1000)),
               lambda c: 1000 * c.jacket.wall_thickness),
    SweepParam("Film-cooling fraction [%]", 0, 20, lambda c, v: replace(c, film_fraction=v / 100),
               lambda c: 100 * c.film_fraction),
    SweepParam("Altitude [km]", 0, 40,
               lambda c, v: replace(c, climb=None, ambient_pressure=atm_pressure(v * 1000)),
               lambda c: 0.0),
    SweepParam("Turbine pressure ratio", 1.1, 30,
               lambda c, v: replace(c, turbopump=replace(c.turbopump, pressure_ratio=v)),
               lambda c: c.turbopump.pressure_ratio),
]}

# metrics shown by default in the app, in display order
STEADY_METRICS = ["Isp [s]", "Thrust [kN]", "Chamber pressure [bar]", "Mixture ratio O/F",
                  "Max wall temperature [K]", "Fuel out of jacket [K]", "Pump power [kW]",
                  "Turbine power [kW]", "Gas-generator flow [kg/s]", "System Isp [s]",
                  "Exit pressure [bar]", "Jacket pressure drop [bar]", "Heat to fuel [kW]",
                  "Chamber temperature [K]", "Mass flow [kg/s]"]
TRANSIENT_METRICS = ["Rise time to 90% p_c [ms]", "Total impulse [kN·s]", "Average Isp over the run [s]"]


def steady_row(cfg: FullEngineConfig) -> dict:
    """Steady operating point flattened to numbers (NaN where the engine cannot run)."""
    op = steady_operating_point(cfg)
    if op is None:
        row = {m: math.nan for m in STEADY_METRICS}
        row["Nozzle regime"] = "engine cannot run"
        return row
    ns, js = op["nozzle"], op["jacket"]
    regen = cfg.cooling == "regen"
    return {
        "Isp [s]": ns.isp, "Thrust [kN]": ns.thrust / 1e3, "Chamber pressure [bar]": op["p_c"] / 1e5,
        "Mixture ratio O/F": op["of"], "Max wall temperature [K]": float(js.T_wg.max()),
        "Fuel out of jacket [K]": js.T_out, "Pump power [kW]": op["pump_power"] / 1e3,
        "Turbine power [kW]": op["turbine_power"] / 1e3, "Gas-generator flow [kg/s]": op["mdot_gg"],
        "System Isp [s]": op["isp_system"], "Exit pressure [bar]": ns.pe / 1e5,
        "Jacket pressure drop [bar]": js.dp / 1e5 if regen else 0.0, "Heat to fuel [kW]": js.Q_total / 1e3,
        "Chamber temperature [K]": op["T_c"], "Mass flow [kg/s]": op["mdot_f"] + op["mdot_ox"],
        "Nozzle regime": ns.regime,
    }


def transient_row(cfg: FullEngineConfig) -> dict:
    res = simulate_engine(cfg, n_out=250)
    burn = res.full_burn()
    k = res.steady_index()
    used = res.total_propellant()
    rise_ms = math.nan
    if burn.any() and res.thrust[k] > 0.0 and res.mdot_in[k] > 1e-9:
        k_ref = k
        if cfg.throttle_time is not None:
            pre = np.where((res.t < cfg.throttle_time) & burn)[0]
            if pre.size:
                k_ref = int(pre[-1])
        p_ref = res.p_c[k_ref]
        if p_ref > cfg.ambient_pressure * 1.02:
            hit = np.where((res.t >= cfg.valve_open_time) & (res.p_c >= 0.9 * p_ref))[0]
            if hit.size:
                rise_ms = 1000 * float(res.t[hit[0]] - cfg.valve_open_time)
    return {"Rise time to 90% p_c [ms]": rise_ms,
            "Total impulse [kN·s]": res.total_impulse / 1e3,
            "Average Isp over the run [s]": res.total_impulse / (used * G0) if used > 0 else math.nan}


def run_sweep(cfg: FullEngineConfig, param: str, values, transient: bool = False) -> list:
    """One dict per value: the swept value, steady metrics, limits and (optionally) transient metrics."""
    p = PARAMS[param]
    rows = []
    for v in values:
        v = int(round(v)) if p.integer else float(v)
        c = p.apply(cfg, v)
        row = {param: v, **steady_row(c),
               "Wall limit [K]": c.jacket.T_wall_limit, "Fuel limit [K]": c.propellant.fuel.T_limit,
               "Channels fit": c.cooling != "regen" or c.jacket.fits(c.nozzle.throat_diameter)}
        if transient:
            try:
                row.update(transient_row(c))
            except RuntimeError:
                row.update({m: math.nan for m in TRANSIENT_METRICS})
        rows.append(row)
    return rows
