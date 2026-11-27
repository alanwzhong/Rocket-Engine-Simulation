"""Run with:  python -m pytest -q   (from the rocket_sim folder)"""
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.gas import GASES
from core.nozzle import (NozzleGeometry, solve_nozzle, critical_back_pressure_ratios,
                         area_ratio, mach_from_area_ratio, shock_M2)
from core.transient import EngineConfig, simulate, steady_chamber_pressure
from core import validation

AIR = GASES["Air (cold gas)"]


def test_area_mach_table():
    # Anderson / isentropic tables, gamma = 1.4
    assert area_ratio(2.0, 1.4) == pytest.approx(1.6875, rel=1e-4)
    assert mach_from_area_ratio(2.0, 1.4, True) == pytest.approx(2.197, rel=1e-3)
    assert mach_from_area_ratio(2.0, 1.4, False) == pytest.approx(0.306, rel=1e-3)


def test_normal_shock_table():
    assert shock_M2(2.0, 1.4) == pytest.approx(0.5774, rel=1e-3)


def test_critical_pressures_eps2():
    r1, r2, r3, *_ = critical_back_pressure_ratios(2.0, 1.4)
    assert r1 == pytest.approx(0.937, abs=2e-3)
    assert r2 == pytest.approx(0.513, abs=2e-3)
    assert r3 == pytest.approx(0.0939, abs=1e-3)


@pytest.mark.parametrize("pb", [0.99e5, 0.7e5, 0.3e5, 0.0939e5, 0.0])
def test_nozzle_conservation_all_regimes(pb):
    geo = NozzleGeometry(0.02, 2.0)
    assert validation.nozzle_energy_check(1e5, 300, pb, AIR, geo)["passed"]
    assert validation.nozzle_mass_check(1e5, 300, pb, AIR, geo)["passed"]


def test_pump_fed_reaches_analytical_steady_state():
    cfg = EngineConfig(GASES["LOX/RP-1 products (approx)"], NozzleGeometry(0.06, 8.0))
    res = simulate(cfg)
    for c in validation.run_all(res):
        assert c["passed"], c


def test_blowdown_conservation():
    cfg = EngineConfig(GASES["Nitrogen (cold gas)"], NozzleGeometry(0.008, 20), feed_mode="blowdown",
                       chamber_volume=1e-4, valve_area=3e-5, valve_close_time=5, t_end=6, ambient_pressure=0)
    res = simulate(cfg)
    for c in validation.run_all(res):
        assert c["passed"], c


# ---------------------------------------------------------------- full engine
from core.combustion import PROPELLANTS
from core.engine import FullEngineConfig, simulate_engine, steady_operating_point
from core.cooling import CoolingJacket


def test_combustion_table_sanity():
    # NASA CEA reference points (approx.): LOX/LH2 O/F 6 ~3450 K; LOX/RP-1 O/F 2.4 ~3570 K at 50 bar
    assert PROPELLANTS["LOX / Hydrogen"].flame_temperature(6.0) == pytest.approx(3450, rel=0.03)
    assert PROPELLANTS["LOX / RP-1 (kerosene)"].flame_temperature(2.4) == pytest.approx(3570, rel=0.03)
    assert PROPELLANTS["LOX / Hydrogen"].c_star(6.0) == pytest.approx(2330, rel=0.05)


@pytest.mark.parametrize("name", list(PROPELLANTS))
@pytest.mark.parametrize("cooling", ["regen", "none"])
def test_full_engine_conservation(name, cooling):
    res = simulate_engine(FullEngineConfig(PROPELLANTS[name], NozzleGeometry(0.062, 6.0), cooling=cooling))
    for c in validation.engine_checks(res):
        assert c["passed"], c


def test_regen_jacket_cools_wall_and_heats_fuel():
    P = PROPELLANTS["LOX / Methane"]
    hot = steady_operating_point(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), cooling="none"))
    cool = steady_operating_point(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), cooling="regen"))
    assert cool["jacket"].T_wg.max() < 0.5 * hot["jacket"].T_wg.max()
    assert cool["jacket"].T_out > P.fuel.T_tank + 50
    # peak heat flux is at the throat
    js = cool["jacket"]
    assert abs(js.x[int(js.q.argmax())]) < 0.02


def test_valves_set_mixture_ratio():
    P = PROPELLANTS["LOX / Methane"]
    base = steady_operating_point(FullEngineConfig(P, NozzleGeometry(0.062, 6.0)))
    lean = steady_operating_point(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), fuel_valve=0.5))
    assert lean["of"] > base["of"]


# ---------------------------------------------------------------- comparison metrics
from core.performance import comparison_metrics, jet_power


@pytest.mark.parametrize("kind", ["basic", "blowdown", "full"])
def test_comparison_metrics_are_physical(kind):
    if kind == "full":
        res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0)))
    elif kind == "basic":
        res = simulate(EngineConfig(GASES["LOX/RP-1 products (approx)"], NozzleGeometry(0.06, 8.0)))
    else:
        res = simulate(EngineConfig(GASES["Nitrogen (cold gas)"], NozzleGeometry(0.008, 20), feed_mode="blowdown",
                                    chamber_volume=1e-4, valve_area=3e-5, valve_close_time=5, t_end=6,
                                    ambient_pressure=0))
    m = comparison_metrics(res)
    # the jet cannot carry more energy than the enthalpy that entered the nozzle (first law)
    assert 0.0 < m["Jet kinetic energy (work output) [MJ]"] < m["Enthalpy into nozzle [MJ]"]
    assert 0.0 < m["Nozzle conversion efficiency [%]"] < 100.0
    # ideal-nozzle check at one instant: ½ṁVe² from the exit Mach number equals ½·ṁ·Ve² from the nozzle solver
    k = int(np.argmax(res.thrust))
    gas = res.gases[k] if kind == "full" else res.config.gas
    s = solve_nozzle(res.p_c[k], res.T_c[k], res.config.ambient_pressure, gas, res.config.nozzle)
    assert jet_power(res)[k] == pytest.approx(0.5 * s.mdot * s.Ve ** 2, rel=1e-9)
    # average Isp sits below the peak instantaneous Isp (start-up and shut-down drag it down)
    assert m["Average Isp = I ÷ (m·g0) [s]"] <= res.isp.max() * 1.001


@pytest.mark.parametrize("kind", ["basic", "full"])
def test_transient_settles_to_steady_prediction(kind):
    from core.performance import steady_vs_transient
    if kind == "full":
        res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0)))
    else:
        res = simulate(EngineConfig(GASES["LOX/RP-1 products (approx)"], NozzleGeometry(0.06, 8.0)))
    sp, rows = steady_vs_transient(res)
    assert sp is not None
    for r in rows:     # by the end of a 2 s burn the chamber has long since settled
        assert abs(r["Difference [%]"]) < 1.0, r


def test_basic_energy_balance_closes():
    from core.performance import energy_balance
    res = simulate(EngineConfig(GASES["LOX/RP-1 products (approx)"], NozzleGeometry(0.06, 8.0), hA_wall=500.0))
    eb = energy_balance(res)
    assert eb["relative residual"] < 1e-6
    assert eb["Heat lost through wall"] > 0
    assert 0 < eb["Jet kinetic energy (work output)"] < eb["Enthalpy into nozzle"]


# ---------------------------------------------------------------- missions
from core.transient import EngineConfig as BasicConfig
from core.gas import GASES
from game.missions import MISSIONS

BASIC_DEFAULTS = {"pump": dict(mdot_feed=5.0, chamber_volume=0.01, throat_diameter=0.06, expansion_ratio=8.0),
                  "blowdown": dict(tank_p_init=200e5, tank_volume=0.05, valve_area=30e-6, chamber_volume=0.01,
                                   throat_diameter=0.008, expansion_ratio=20.0)}


def _run_mission(key, choices):
    """Run a mission with the app's default slider values overridden by `choices`."""
    m = MISSIONS[key]
    if m.kind == "full":
        kw = {k: v for k, v in m.locked.items() if k not in ("propellant", "material")}
        kw.update(choices)
        return m.evaluate(simulate_engine(FullEngineConfig(PROPELLANTS[m.locked["propellant"]],
                                                           NozzleGeometry(0.062, 6.0), **kw)))
    kw = dict(BASIC_DEFAULTS[m.locked["feed_mode"]]); kw.update(choices)
    geom = NozzleGeometry(kw.pop("throat_diameter"), kw.pop("expansion_ratio"))
    locked = {k: v for k, v in m.locked.items() if k != "gas"}
    locked.setdefault("T_feed", locked.get("tank_T_init", 300.0))
    return m.evaluate(simulate(BasicConfig(GASES[m.locked["gas"]], geom, **locked, **kw)))


@pytest.mark.parametrize("key", list(MISSIONS))
def test_mission_fails_at_defaults_and_is_solvable(key):
    start = _run_mission(key, {})
    assert not start.passed and start.score == 0.0, "mission should need some engineering to pass"
    assert any(not o.ok for o in start.objectives)
    solved = _run_mission(key, MISSIONS[key].solution)
    assert solved.passed, [(o.name, o.actual) for o in solved.objectives if not o.ok]
    assert 0.0 < solved.score <= 100.0
