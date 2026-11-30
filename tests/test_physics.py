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
    cfg = EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0))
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
        res = simulate(EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0)))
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
        res = simulate(EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0)))
    sp, rows = steady_vs_transient(res)
    assert sp is not None
    for r in rows:     # by the end of a 2 s burn the chamber has long since settled
        assert abs(r["Difference [%]"]) < 1.0, r


def test_basic_energy_balance_closes():
    from core.performance import energy_balance
    res = simulate(EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0), hA_wall=500.0))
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
        geom = NozzleGeometry(kw.pop("throat_diameter", 0.062), kw.pop("expansion_ratio", 6.0))
        kw.setdefault("chamber_volume", 1.1 * geom.At)          # the app's default L* = 1.1 m
        return m.evaluate(simulate_engine(FullEngineConfig(PROPELLANTS[m.locked["propellant"]], geom, **kw)))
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


# ---------------------------------------------------------------- atmosphere & climbing burns
from core.atmosphere import pressure as atm_pressure, temperature as atm_temperature


@pytest.mark.parametrize("h, p_ref, T_ref", [(0, 101325.0, 288.15), (5000, 54019.9, 255.65),
                                              (11000, 22632.1, 216.65), (20000, 5474.89, 216.65),
                                              (32000, 868.02, 228.65), (47000, 110.91, 270.65)])
def test_standard_atmosphere_table(h, p_ref, T_ref):
    # U.S. Standard Atmosphere 1976 tabulated values
    assert atm_pressure(h) == pytest.approx(p_ref, rel=1e-4)
    assert atm_temperature(h) == pytest.approx(T_ref, abs=0.01)


def test_full_engine_climb_passes_through_all_supersonic_regimes():
    res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 10.0),
                                           climb=(0.0, 25000.0), valve_close_time=4.05, t_end=4.5))
    burn = res.stroke >= 1.0
    assert np.all(np.diff(res.pa[burn]) <= 0)                       # back pressure only falls during the climb
    seen = {r.split(" ")[0] for r, b in zip(res.regime, burn) if b}
    assert {"Over-expanded", "Ideally", "Under-expanded"} <= seen
    assert res.isp[burn][-1] > res.isp[burn][0] + 20                # Isp rises with altitude
    for c in validation.engine_checks(res):
        assert c["passed"], c


def test_basic_lab_climb_conserves_mass_and_energy():
    res = simulate(EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0), climb=(0.0, 30000.0)))
    assert res.pa[0] == pytest.approx(101325.0) and res.pa[-1] < 1200.0
    for c in validation.run_all(res):
        assert c["passed"], c


# ---------------------------------------------------------------- nozzle divergence loss
def test_divergence_factor_reduces_momentum_thrust_only():
    g = NozzleGeometry(0.02, 4.0, half_angle_div_deg=15.0)
    assert g.divergence_factor == pytest.approx(0.98296, rel=1e-4)        # (1 + cos 15°)/2
    ideal = NozzleGeometry(0.02, 4.0, divergence_loss=False)
    a, b = solve_nozzle(20e5, 3000, 1e5, AIR, g), solve_nozzle(20e5, 3000, 1e5, AIR, ideal)
    assert a.mdot == b.mdot and a.Ve == b.Ve                              # flow itself is unchanged
    assert a.thrust == pytest.approx(g.divergence_factor * b.mdot * b.Ve + (b.pe - 1e5) * ideal.Ae, rel=1e-12)
    assert NozzleGeometry(0.02, 1.0).divergence_factor == 1.0             # converging-only: no cone


# ---------------------------------------------------------------- equilibrium-table gas presets
def test_hot_gas_presets_come_from_equilibrium_table():
    P = PROPELLANTS["LOX / RP-1 (kerosene)"]
    g = GASES["LOX/RP-1 products (O/F 2.4)"]
    assert g.T_typical == pytest.approx(P.flame_temperature(2.4), abs=0.1)
    assert g.gamma == pytest.approx(P.products(2.4).gamma, abs=1e-4)
    assert g.molar_mass == pytest.approx(P.products(2.4).molar_mass, abs=1e-3)


# ---------------------------------------------------------------- turbopump cycles
from core.turbopump import Turbopump


def test_gas_generator_closes_power_balance_and_costs_isp():
    cfg = FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0),
                           turbopump=Turbopump("gas_generator", pressure_ratio=20.0, T_inlet=900.0))
    res = simulate_engine(cfg)
    k = res.steady_index()
    assert res.turbine_power[k] == pytest.approx(res.pump_power[k], rel=1e-9)
    assert 0.005 < res.mdot_gg[k] / res.mdot_in[k] < 0.08                # a few % of the main flow
    assert res.isp_system[k] < res.isp[k]
    assert res.M_gg[-1] > 0
    for c in validation.engine_checks(res):                              # tanks + chamber + exhaust + GG mass
        assert c["passed"], c


def test_expander_turbine_needs_jacket_heat():
    P = PROPELLANTS["LOX / Methane"]
    base = steady_operating_point(FullEngineConfig(P, NozzleGeometry(0.062, 6.0)))
    exp = steady_operating_point(FullEngineConfig(P, NozzleGeometry(0.062, 6.0),
                                                  turbopump=Turbopump("expander", pressure_ratio=1.5)))
    assert exp["mdot_f"] < base["mdot_f"]                                 # turbine pressure drop in the fuel line
    assert exp["turbine_power"] > 0
    cold = steady_operating_point(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), cooling="none",
                                                   turbopump=Turbopump("expander", pressure_ratio=1.5)))
    assert cold["turbine_power"] == 0.0                                  # no regen heat, no turbine
    res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / RP-1 (kerosene)"], NozzleGeometry(0.062, 6.0),
                                           turbopump=Turbopump("expander", pressure_ratio=1.5)))
    assert any("not possible" in w for w in res.warnings)


# ---------------------------------------------------------------- film cooling
def test_film_cooling_cools_wall_at_an_isp_cost():
    P = PROPELLANTS["LOX / Methane"]
    ops = [steady_operating_point(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), film_fraction=f))
           for f in (0.0, 0.05, 0.10, 0.20)]
    walls = [op["jacket"].T_wg.max() for op in ops]
    assert all(a > b for a, b in zip(walls, walls[1:]))
    assert ops[-1]["nozzle"].isp < ops[0]["nozzle"].isp
    res = simulate_engine(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), film_fraction=0.1))
    for c in validation.engine_checks(res):                              # jacket heat = fuel enthalpy rise, etc.
        assert c["passed"], c


# ---------------------------------------------------------------- sweeps & export
from core.sweep import run_sweep, PARAMS
from core import export


def test_sweep_every_parameter_runs():
    cfg = FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0),
                           turbopump=Turbopump("gas_generator"))
    for name, p in PARAMS.items():
        rows = run_sweep(cfg, name, np.linspace(p.lo, p.hi, 3))
        assert len(rows) == 3 and all(name in r for r in rows)
    rows = run_sweep(cfg, "Altitude [km]", [0, 10, 30])
    assert rows[0]["Isp [s]"] < rows[1]["Isp [s]"] < rows[2]["Isp [s]"]


def test_export_tables():
    res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0), climb=(0, 10000)))
    df = export.history_frame(res)
    assert len(df) == res.t.size and "Altitude [km]" in df and "Hottest wall [K]" in df
    csv = export.to_csv(df).decode("utf-8-sig")
    assert csv.splitlines()[0].startswith("t [s],") and csv.count("\n") == res.t.size + 1
    basic = simulate(EngineConfig(GASES["Nitrogen (cold gas)"], NozzleGeometry(0.008, 20), feed_mode="blowdown",
                                  chamber_volume=1e-4, valve_area=3e-5, valve_close_time=5, t_end=6, ambient_pressure=0))
    assert "Tank pressure [bar]" in export.history_frame(basic)
    assert len(export.summary_frame(basic)) > 5
