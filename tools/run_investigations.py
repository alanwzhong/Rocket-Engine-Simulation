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

from core.gas import GASES, RP1_PRODUCTS
from core.nozzle import NozzleGeometry
from core.combustion import PROPELLANTS
from core.engine import FullEngineConfig, simulate_engine, steady_operating_point
from core.transient import EngineConfig, simulate
from core import validation
from core.investigations import (base_cfg, inv_mixture_ratio, inv_cooling, inv_channels, inv_expansion,  # noqa: F401
                                 inv_lstar)
from game.missions import MISSIONS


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
    pump = EngineConfig(GASES[RP1_PRODUCTS], NozzleGeometry(0.06, 8.0))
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
    for b in validation.gas_dynamics_benchmarks():
        out["tables"].append({"quantity": b["Quantity"], "model": b["Model"], "reference": b["Reference"],
                              "rel_error": b["Relative error"]})
    for b in validation.combustion_benchmarks():
        out["cea"].append({"quantity": b["Quantity"], "model": b["Model"], "reference": b["Reference"],
                           "rel_error": b["Relative error"]})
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
