"""
Report data generator: runs the five investigations, the validation checks, the
steady-vs-transient comparison and the mission replays, and writes every number to JSON.

Run from the project folder:
    python tools/run_investigations.py  results.json

Uses only the physics core (core/, game/); no Streamlit.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.gas import GASES
from core.nozzle import (NozzleGeometry, area_ratio, mach_from_area_ratio, shock_M2,
                         critical_back_pressure_ratios, solve_nozzle)
from core.combustion import PROPELLANTS
from core.cooling import CoolingJacket
from core.engine import FullEngineConfig, simulate_engine, steady_operating_point, P_TANK
from core.flow_devices import pump_power
from core.transient import EngineConfig, simulate, steady_chamber_pressure
from core import validation
from game.missions import MISSIONS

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
ALTS = [("Sea level", 0, 101325.0), ("5 km", 5, 54020.0), ("10 km", 10, 26500.0),
        ("20 km", 20, 5529.0), ("Vacuum", 99, 0.0)]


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
    gas = GASES["LOX/RP-1 products (O/F 2.4)"]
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


# ---------------------------------------------------------------- comparison of propellants
def comparison_propellants():
    out = []
    for name, prop in PROPELLANTS.items():
        cfg = base_cfg(propellant=prop)
        res = simulate_engine(cfg)
        s = res.summary()
        out.append({"propellant": name, **{k: (v if v is None or isinstance(v, str) else float(v)) for k, v in s.items()},
                    "warnings": res.warnings})
    return out


# ---------------------------------------------------------------- steady vs transient
def steady_vs_transient():
    cfg = base_cfg()
    res = simulate_engine(cfg)
    op = steady_operating_point(cfg)
    k = res.steady_index()
    # down-sample for plotting, keeping the start-up and shut-down detail
    keep = np.unique(np.concatenate([np.linspace(0, res.t.size - 1, 120).astype(int),
                                     np.where((res.t < 0.2) | ((res.t > 1.95) & (res.t < 2.2)))[0][::3]]))
    series = [{"t": float(res.t[i]), "p_c_bar": float(res.p_c[i] / 1e5), "thrust_kN": float(res.thrust[i] / 1e3),
               "m_c_g": float(res.m_c[i] * 1000), "mdot_in": float(res.mdot_in[i]), "mdot_out": float(res.mdot_out[i]),
               "m_ft": float(res.m_ft[i]), "m_ot": float(res.m_ot[i])} for i in keep]
    p90 = 0.9 * op["p_c"]
    i90 = np.where((res.t >= cfg.valve_open_time) & (res.p_c >= p90))[0][0]
    return {"series": series, "p_ss_bar": op["p_c"] / 1e5, "p_ode_bar": float(res.p_c[k] / 1e5),
            "rel_err": float(abs(res.p_c[k] - op["p_c"]) / op["p_c"]),
            "t90_after_open_ms": float(1000 * (res.t[i90] - cfg.valve_open_time)),
            "valve_ramp_ms": 1000 * cfg.valve_ramp, "m_c_ss_g": float(res.m_c[k] * 1000),
            "residence_ms": float(1000 * res.m_c[k] / res.mdot_out[k])}


# ---------------------------------------------------------------- validation
def validation_all():
    out = {"engine": [], "basic": [], "tables": [], "cea": [], "solver": []}
    for name, prop in PROPELLANTS.items():
        for cooling in ("regen", "none"):
            res = simulate_engine(base_cfg(propellant=prop, cooling=cooling))
            for c in validation.engine_checks(res):
                out["engine"].append({"case": f"{name}, {cooling}", "check": c["check"],
                                      "rel_error": float(c["rel_error"]), "passed": bool(c["passed"])})
    pump = EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0))
    blow = EngineConfig(GASES["Nitrogen (cold gas)"], NozzleGeometry(0.008, 20), feed_mode="blowdown",
                        chamber_volume=1e-4, valve_area=3e-5, valve_close_time=5, t_end=6, ambient_pressure=0)
    for label, cfg in (("Basic lab, pump-fed LOX/RP-1", pump), ("Basic lab, N2 blowdown in vacuum", blow)):
        for c in validation.run_all(simulate(cfg)):
            out["basic"].append({"case": label, "check": c["check"], "rel_error": float(c["rel_error"]),
                                 "passed": bool(c["passed"])})
    s = validation.solver_sensitivity(pump)
    out["solver"].append({"case": "Basic lab total impulse, rtol 1e-5 vs 1e-10", "rel_error": float(s["rel_error"])})
    a = simulate_engine(base_cfg(), rtol=1e-5, atol=1e-7).total_impulse
    b = simulate_engine(base_cfg(), rtol=1e-9, atol=1e-11).total_impulse
    out["solver"].append({"case": "Full engine total impulse, rtol 1e-5 vs 1e-9", "rel_error": abs(a - b) / b,
                          "I_loose": a, "I_tight": b})
    a = simulate_engine(base_cfg(), n_out=200).p_c
    b = simulate_engine(base_cfg(), n_out=800)
    out["solver"].append({"case": "Full engine steady p_c, 200 vs 800 output points",
                          "rel_error": float(abs(a.max() - b.p_c.max()) / b.p_c.max())})
    r1, r2, r3, *_ = critical_back_pressure_ratios(2.0, 1.4)
    for q, sim, ref in [("A/A* at M = 2.0", area_ratio(2.0, 1.4), 1.6875),
                        ("Supersonic M at A/A* = 2.0", mach_from_area_ratio(2.0, 1.4, True), 2.197),
                        ("Subsonic M at A/A* = 2.0", mach_from_area_ratio(2.0, 1.4, False), 0.306),
                        ("Normal shock M2 for M1 = 2.0", shock_M2(2.0, 1.4), 0.5774),
                        ("1st critical pb/p0, eps = 2", r1, 0.937), ("2nd critical pb/p0, eps = 2", r2, 0.513),
                        ("3rd critical pb/p0, eps = 2", r3, 0.0939)]:
        out["tables"].append({"quantity": q, "model": sim, "reference": ref, "rel_error": abs(sim - ref) / ref})
    for q, sim, ref in [("LOX/LH2 flame T, O/F 6", PROPELLANTS["LOX / Hydrogen"].flame_temperature(6.0), 3450),
                        ("LOX/RP-1 flame T, O/F 2.4", PROPELLANTS["LOX / RP-1 (kerosene)"].flame_temperature(2.4), 3570),
                        ("LOX/LH2 c*, O/F 6", PROPELLANTS["LOX / Hydrogen"].c_star(6.0), 2330)]:
        out["cea"].append({"quantity": q, "model": sim, "reference": ref, "rel_error": abs(sim - ref) / ref})
    return out


# ---------------------------------------------------------------- missions
BASIC_DEFAULTS = {"pump": dict(mdot_feed=5.0, chamber_volume=0.01, throat_diameter=0.06, expansion_ratio=8.0),
                  "blowdown": dict(tank_p_init=200e5, tank_volume=0.05, valve_area=30e-6, chamber_volume=0.01,
                                   throat_diameter=0.008, expansion_ratio=20.0)}


def _run_mission(key, choices):
    m = MISSIONS[key]
    if m.kind == "full":
        kw = {k: v for k, v in m.locked.items() if k not in ("propellant", "material")}
        kw.update(choices)
        geom = NozzleGeometry(kw.pop("throat_diameter", 0.062), kw.pop("expansion_ratio", 6.0))
        kw.setdefault("chamber_volume", 1.1 * geom.At)          # the app's default L* = 1.1 m
        return m.evaluate(simulate_engine(FullEngineConfig(PROPELLANTS[m.locked["propellant"]], geom, **kw)))
    kw = dict(BASIC_DEFAULTS[m.locked["feed_mode"]]); kw.update(choices)
    geom = NozzleGeometry(kw.pop("throat_diameter"), kw.pop("expansion_ratio"))
    locked = {k: v for k, v in m.locked.items() if k != "gas"}
    locked.setdefault("T_feed", locked.get("tank_T_init", 300.0))
    return m.evaluate(simulate(EngineConfig(GASES[m.locked["gas"]], geom, **locked, **kw)))


def missions():
    out = []
    for key, m in MISSIONS.items():
        d, s = _run_mission(key, {}), _run_mission(key, m.solution)
        out.append({"title": m.title, "solution": {k: float(v) for k, v in m.solution.items()},
                    "default_met": sum(o.ok for o in d.objectives), "n_obj": len(d.objectives),
                    "default_failed": [f"{o.name}: {o.actual} (needs {o.target})" for o in d.objectives if not o.ok],
                    "solved_passed": s.passed, "score": s.score, "score_text": s.score_text})
    return out


def main(path):
    t0 = time.time()
    data = {}
    for name, fn in [("inv1_mixture", inv_mixture_ratio), ("inv2_cooling", inv_cooling),
                     ("inv3_channels", inv_channels), ("inv4_expansion", inv_expansion),
                     ("inv5_lstar", inv_lstar), ("comparison", comparison_propellants),
                     ("steady_vs_transient", steady_vs_transient), ("validation", validation_all),
                     ("missions", missions)]:
        t = time.time()
        data[name] = fn()
        print(f"{name}: {time.time() - t:.1f} s", flush=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    print(f"wrote {path} in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "results.json")
