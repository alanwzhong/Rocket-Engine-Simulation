"""
The five report investigations (Deliverable 5: "results from at least five investigations").
Each returns plain dicts/lists, so the app's Investigations Lab, tools/run_investigations.py and the
tests all use the same numbers. All runs use the app's default Full Engine settings unless stated.

  1. Mixture ratio: LOX-valve sweep, and Isp / flame temperature vs O/F
  2. Cooling: regenerative jacket vs bare wall, for all three propellant combinations
  3. Cooling-channel design: channel count and channel height vs wall temperature and pump power
  4. Nozzle expansion ratio vs altitude (sea level to vacuum)
  5. Chamber L* vs start-up time (transient), against the first-order filling-time theory

No Streamlit imports.
"""
from __future__ import annotations

import math

import numpy as np

from .gas import GASES, RP1_PRODUCTS
from .nozzle import NozzleGeometry, solve_nozzle
from .combustion import PROPELLANTS
from .cooling import CoolingJacket
from .engine import FullEngineConfig, steady_operating_point, P_TANK
from .flow_devices import pump_power
from .atmosphere import pressure as atm_pressure
from .transient import EngineConfig, simulate, steady_chamber_pressure

CH4 = PROPELLANTS["LOX / Methane"]
GEOM = lambda eps=6.0, dt=0.062: NozzleGeometry(dt, eps)


def base_cfg(**kw):
    """The app's default Full Engine Lab settings (LOX/methane, 62 mm throat, eps 6, L* 1.1 m, 2 s burn)."""
    prop = kw.pop("propellant", CH4)
    geom = kw.pop("nozzle", GEOM())
    d = dict(chamber_volume=1.1 * geom.At, valve_open_time=0.05, valve_close_time=2.05, t_end=2.75)
    d.update(kw)
    return FullEngineConfig(prop, geom, **d)


def op_row(cfg, op):
    """Flatten a steady operating point into report numbers."""
    if op is None:
        return None
    ns, js = op["nozzle"], op["jacket"]
    fuel, ox = cfg.propellant.fuel, cfg.propellant.ox
    W = (pump_power(op["mdot_f"], P_TANK, cfg.p_fuel_supply, fuel.rho, cfg.pump_efficiency)
         + pump_power(op["mdot_ox"], P_TANK, cfg.p_ox_supply, ox.rho, cfg.pump_efficiency))
    return {"of": op["of"], "p_c_bar": op["p_c"] / 1e5, "T_c": op["T_c"],
            "mdot": op["mdot_f"] + op["mdot_ox"], "mdot_f": op["mdot_f"], "mdot_ox": op["mdot_ox"],
            "thrust_kN": ns.thrust / 1e3, "isp": ns.isp, "regime": ns.regime, "pe_bar": ns.pe / 1e5,
            "Twg_max": float(js.T_wg.max()), "T_fuel_out": js.T_out, "Q_kW": js.Q_total / 1e3,
            "dp_jacket_bar": js.dp / 1e5 if cfg.cooling == "regen" else 0.0,
            "v_cool": js.velocity if cfg.cooling == "regen" else 0.0,
            "pump_kW": W / 1e3, "wall_limit": cfg.jacket.T_wall_limit, "fuel_limit": fuel.T_limit}


# ---------------------------------------------------------------- investigation 1
def inv_mixture_ratio():
    rows = []
    for ov in np.round(np.arange(0.30, 1.0001, 0.05), 2):
        cfg = base_cfg(ox_valve=float(ov))
        r = op_row(cfg, steady_operating_point(cfg))
        if r:
            r["ox_valve_pct"] = int(round(100 * ov))
            rows.append(r)
    # ideal Isp vs O/F at the default chamber pressure (the app's performance map)
    p_ref = op_row(base_cfg(), steady_operating_point(base_cfg()))["p_c_bar"] * 1e5
    curve = []
    for of in np.linspace(CH4.of_min, CH4.of_max, 41):
        s = solve_nozzle(p_ref, CH4.flame_temperature(of), 101325.0, CH4.products(of), GEOM())
        curve.append({"of": float(of), "isp": s.isp, "T_flame": CH4.flame_temperature(of)})
    best = max(curve, key=lambda c: c["isp"])
    tmax = max(curve, key=lambda c: c["T_flame"])
    return {"valve_sweep": rows, "map": curve, "map_p_c_bar": p_ref / 1e5,
            "best_isp_of": best["of"], "best_isp": best["isp"], "peak_T_of": tmax["of"], "peak_T": tmax["T_flame"]}


# ---------------------------------------------------------------- investigation 2
def inv_cooling():
    rows = []
    for name, prop in PROPELLANTS.items():
        for cooling in ("regen", "none"):
            cfg = base_cfg(propellant=prop, cooling=cooling)
            r = op_row(cfg, steady_operating_point(cfg))
            r.update(propellant=name, cooling=cooling)
            rows.append(r)
    return rows


# ---------------------------------------------------------------- investigation 3
def inv_channels():
    rows = []
    for n in range(40, 120, 5):
        jk = CoolingJacket(n_channels=n)
        cfg = base_cfg(jacket=jk)
        r = op_row(cfg, steady_operating_point(cfg))
        if r:
            r["n_channels"] = n
            r["fits"] = jk.fits(cfg.nozzle.throat_diameter)
            rows.append(r)
    heights = []
    for h in [1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0]:
        jk = CoolingJacket(channel_height=h / 1000)
        cfg = base_cfg(jacket=jk)
        r = op_row(cfg, steady_operating_point(cfg))
        if r:
            r["h_mm"] = h
            heights.append(r)
    return {"count": rows, "height": heights}


# ---------------------------------------------------------------- investigation 4
ALTS = [("Sea level", 0, atm_pressure(0.0)), ("5 km", 5, atm_pressure(5000.0)), ("10 km", 10, atm_pressure(10000.0)),
        ("20 km", 20, atm_pressure(20000.0)), ("Vacuum", 99, 0.0)]      # U.S. Standard Atmosphere 1976


def inv_expansion():
    rows = []
    for label, km, pa in ALTS:
        for eps in [2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80]:
            cfg = base_cfg(nozzle=GEOM(eps), ambient_pressure=pa)
            op = steady_operating_point(cfg)
            if op is None:
                continue
            r = op_row(cfg, op)
            rows.append({"alt": label, "km": km, "pa_bar": pa / 1e5, "eps": eps, "isp": r["isp"],
                         "thrust_kN": r["thrust_kN"], "pe_bar": r["pe_bar"], "regime": r["regime"],
                         "separation_risk": pa > 0 and r["pe_bar"] * 1e5 < 0.4 * pa})
    best = {}
    for r in rows:
        if not r["regime"].startswith(("Ideally", "Over", "Under")):
            continue
        b = best.get(r["alt"])
        if b is None or r["isp"] > b["isp"]:
            best[r["alt"]] = r
    return {"rows": rows, "best": best}


# ---------------------------------------------------------------- investigation 5
def inv_lstar():
    gas = GASES[RP1_PRODUCTS]
    geom = NozzleGeometry(0.06, 8.0)
    G = math.sqrt(gas.gamma) * (2 / (gas.gamma + 1)) ** ((gas.gamma + 1) / (2 * (gas.gamma - 1)))
    rows = []
    for L in [0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0]:
        cfg = EngineConfig(gas, geom, chamber_volume=L * geom.At, mdot_feed=5.0, T_feed=3500.0,
                           valve_open_time=0.01, valve_close_time=0.12, t_end=0.15)
        res = simulate(cfg, n_out=4000)
        p_ss = steady_chamber_pressure(cfg)
        idx = np.where((res.t >= cfg.valve_open_time) & (res.p_c >= 0.9 * p_ss))[0]
        t90 = float(res.t[idx[0]] - cfg.valve_open_time)
        tau = L / (G * math.sqrt(gas.R * cfg.T_feed))          # tau = L* c* / (R T0)
        t90_th = tau * math.log((p_ss - cfg.ambient_pressure) / (0.1 * p_ss))
        rows.append({"L_star": L, "V_L": cfg.chamber_volume * 1000, "t90_ms": 1000 * t90,
                     "tau_ms": 1000 * tau, "t90_theory_ms": 1000 * t90_th, "p_ss_bar": p_ss / 1e5})
    return rows


INVESTIGATIONS = {
    "1 · Mixture ratio (O/F)": inv_mixture_ratio,
    "2 · Regenerative cooling vs bare wall": inv_cooling,
    "3 · Cooling-channel count and height": inv_channels,
    "4 · Expansion ratio vs altitude": inv_expansion,
    "5 · L* vs start-up time": inv_lstar,
}
