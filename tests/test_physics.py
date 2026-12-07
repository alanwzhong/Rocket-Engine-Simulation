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

from game.missions import run_mission as _run_mission  # the app's defaults + player choices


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
    # shaft balance: turbine power less bearing/gear losses = pump power
    assert cfg.turbopump.mechanical_efficiency * res.turbine_power[k] == pytest.approx(res.pump_power[k], rel=1e-9)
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


# ---------------------------------------------------------------- mid-burn throttle, energy balance, benchmarks
def test_mid_burn_throttle_settles_to_new_steady_point():
    P = PROPELLANTS["LOX / Methane"]
    cfg = FullEngineConfig(P, NozzleGeometry(0.062, 6.0), valve_close_time=3.05, t_end=3.6,
                           throttle_time=1.5, throttle_level=0.6)
    res = simulate_engine(cfg)
    before = int(np.searchsorted(res.t, 1.45))
    k = res.steady_index()
    assert res.t[k] > cfg.throttle_time + cfg.valve_ramp
    assert res.p_c[k] < 0.95 * res.p_c[before] and res.thrust[k] < res.thrust[before]
    assert res.p_c[k] == pytest.approx(steady_operating_point(cfg, stroke=0.6)["p_c"], rel=1e-3)
    for c in validation.engine_checks(res):
        assert c["passed"], c


def test_full_engine_energy_balance_closes():
    from core.performance import engine_energy_balance
    res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0),
                                           turbopump=Turbopump("gas_generator")))
    eb = engine_energy_balance(res)
    assert eb["relative residual"] < 1e-9
    assert 0 < eb["Jet kinetic energy (work output)"] < eb["Enthalpy into nozzle"]
    assert eb["Turbine work"] > eb["Pump work"] > 0          # turbine also covers the mechanical losses


def test_reference_benchmarks_pass():
    for rows in (validation.gas_dynamics_benchmarks(), validation.combustion_benchmarks(),
                 validation.atmosphere_benchmarks()):
        assert rows and all(r["Pass"] for r in rows), [r for r in rows if not r["Pass"]]


def test_solver_sensitivity_studies_pass():
    rows = validation.engine_solver_sensitivity(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0)))
    rows += validation.basic_solver_sensitivity(EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0)))
    assert all(r["Pass"] for r in rows), rows


def test_five_investigations_run_and_show_expected_physics():
    from core.investigations import INVESTIGATIONS
    d = {k[0]: f() for k, f in INVESTIGATIONS.items()}
    assert len(d) == 5
    assert d["1"]["best_isp_of"] < d["1"]["peak_T_of"]                 # best Isp is fuel-rich of peak flame T
    for p in PROPELLANTS:                                              # regen jacket always cools the wall
        rg = next(r for r in d["2"] if r["propellant"] == p and r["cooling"] == "regen")
        no = next(r for r in d["2"] if r["propellant"] == p and r["cooling"] == "none")
        assert rg["Twg_max"] < no["Twg_max"]
    eps = [d["4"]["best"][a]["eps"] for a in ("Sea level", "10 km", "Vacuum")]
    assert eps == sorted(eps) and eps[0] < eps[-1]                     # higher altitude -> bigger best nozzle
    t90 = [r["t90_ms"] for r in d["5"]]
    assert t90 == sorted(t90)                                          # longer L* -> slower start-up


# ---------------------------------------------------------------- regression tests for reviewed bugs
from core.cooling import solve_jacket


@pytest.mark.parametrize("mdot", [1e-7, 1e-5, 1e-3, 0.1, 1.5])
def test_jacket_stays_bounded_at_any_coolant_flow(mdot):
    P = PROPELLANTS["LOX / Methane"]
    gas = P.products(3.0)
    js = solve_jacket(NozzleGeometry(0.062, 6.0), 0.1, CoolingJacket(), P.fuel, gas, 40e5, 3400.0, mdot)
    assert P.fuel.T_tank - 1e-9 <= js.T_out <= js.T_aw.max() + 1e-9
    assert np.all(js.T_cool <= js.T_aw.max() + 1e-9)
    assert np.all((js.T_wg >= P.fuel.T_tank - 1e-9) & (js.T_wg <= js.T_aw.max() + 1e-9))
    assert js.Q_total == pytest.approx(mdot * P.fuel.cp * (js.T_out - P.fuel.T_tank), rel=1e-12)


def test_missions_score_zero_flow_instead_of_crashing():
    P = PROPELLANTS["LOX / Methane"]
    runs = {"booster": simulate(EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0), throttle=0.0,
                                             valve_close_time=1.05, t_end=1.5)),
            "mixture": simulate_engine(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), fuel_valve=0.0, ox_valve=0.0,
                                                        valve_close_time=1.5, t_end=1.9)),
            "cooling": simulate_engine(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), fuel_valve=0.0, ox_valve=0.0,
                                                        valve_close_time=1.5, t_end=1.9))}
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        for key, res in runs.items():
            out = MISSIONS[key].evaluate(res)
            assert not out.passed and out.score == 0.0


def test_throttle_ramps_are_not_counted_as_steady_burn():
    cfg = FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0), throttle_time=1.0,
                           throttle_level=0.5, valve_close_time=2.05, t_end=2.6)
    res = simulate_engine(cfg)
    in_ramp = (res.t < cfg.valve_open_time + cfg.valve_ramp) | (res.t > cfg.valve_close_time - cfg.valve_ramp)
    assert not np.any(res.full_burn() & in_ramp)
    assert res.full_burn().any()


def test_summary_counts_gas_generator_propellant():
    res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0),
                                           turbopump=Turbopump("gas_generator")))
    from core.performance import comparison_metrics
    assert res.summary()["Propellant used [kg]"] == pytest.approx(comparison_metrics(res)["Propellant used [kg]"])
    assert res.summary()["Propellant used [kg]"] > res.M_in[-1]


def test_oxidizer_only_flow_heats_bare_wall_to_recovery_temperature():
    res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0), fuel_valve=0.0))
    k = res.steady_index()
    assert res.mdot_f[k] == 0.0 and res.mdot_out[k] > 0
    assert res.T_wg_max[k] == pytest.approx(res.jackets[k].T_aw.max())


# ---------------------------------------------------------------- campaign & quizzes
from game import campaign, quiz


def test_campaign_covers_every_mission_in_tier_order():
    assert [lv.mission for lv in campaign.LEVELS] == list(MISSIONS)
    order = [t.key for t in campaign.TIERS]
    tiers = [order.index(lv.tier) for lv in campaign.LEVELS]
    assert tiers == sorted(tiers) and set(order) == {lv.tier for lv in campaign.LEVELS}
    assert all(lv.speaker in campaign.CHARACTERS for lv in campaign.LEVELS)
    assert all(MISSIONS[lv.mission].goals for lv in campaign.LEVELS)
    assert campaign.unlocked(set(), 0) and not campaign.unlocked(set(), 1)
    assert campaign.unlocked({"booster"}, 1) and campaign.unlocked(set(), 8, free_play=True)


@pytest.mark.parametrize("key, half_fix", [
    ("expander", {"p_fuel_supply": 90e5}),                    # cools the wall, but the turbine falls short
    ("kerosene", {"film_fraction": 0.15}),                    # film alone leaves the wall just over the limit
    ("kerosene", {"film_fraction": 0.20}),                    # more film fixes the wall but costs too much Isp
    ("impossible", {"throat_diameter": 0.072, "expansion_ratio": 12.0, "p_fuel_supply": 110e5,
                    "p_ox_supply": 90e5}),                    # everything but the turbine
])
def test_hard_missions_need_more_than_one_fix(key, half_fix):
    assert not _run_mission(key, half_fix).passed


def test_quiz_questions_are_well_formed_and_match_the_data():
    from core.investigations import INVESTIGATIONS
    total = 0
    for name, f in INVESTIGATIONS.items():
        qs = quiz.questions(name, f())
        assert sum(q.major for q in qs) == 1 and len(qs) >= 3
        for q in qs:
            assert len(set(q.options)) == len(q.options) >= 3 and 0 <= q.answer < len(q.options)
        total += quiz.max_points(qs)
    assert total > 0
    d1 = INVESTIGATIONS["1 · Mixture ratio (O/F)"]()
    best = next(q for q in quiz.questions("1", d1) if q.qid == "inv1-best")
    assert best.options[best.answer] == f"O/F ≈ {d1['best_isp_of']:.2f}"


# ---------------------------------------------------------------- achievements
from game import achievements as ach


def test_achievement_keys_unique_and_progress_checks():
    keys = [a.key for a in ach.ACHIEVEMENTS]
    assert len(keys) == len(set(keys))
    assert set(a.category for a in ach.ACHIEVEMENTS) == set(ach.CATEGORIES)
    every = {lv.mission: 100.0 for lv in campaign.LEVELS}
    got = ach.check_progress(every, {"booster"}, {}, {}, 3, 10)
    assert {"chief", "perfectionist", "first_try", "lab_rat", "comparison", "tier_impossible"} <= set(got)
    assert ach.check_progress({}, set(), {}, {}, 0, 0) == []


@pytest.mark.parametrize("make, expected", [
    (lambda: simulate(EngineConfig(GASES["LOX/RP-1 products (O/F 2.4)"], NozzleGeometry(0.06, 8.0), mdot_feed=20.0)),
     {"first_light", "heavy_lifter"}),
    (lambda: simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0),
                                              cooling="none")), {"meltdown"}),
    (lambda: simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Hydrogen"], NozzleGeometry(0.062, 40.0),
                                              ambient_pressure=0.0)), {"vacuum", "hydrogen", "supersonic"}),
    (lambda: simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0),
                                              p_fuel_supply=90e5,
                                              turbopump=Turbopump("expander", turbine_efficiency=0.7,
                                                                  pressure_ratio=1.4))),
     {"closed_loop"}),
])
def test_run_achievements_trigger(make, expected):
    assert expected <= set(ach.check_run(make()))


def test_default_engine_earns_only_first_light():
    res = simulate_engine(FullEngineConfig(PROPELLANTS["LOX / Methane"], NozzleGeometry(0.062, 6.0)))
    assert ach.check_run(res) == ["first_light"]


# ---------------------------------------------------------------- regressions
def test_narrow_valve_ramp_and_ulp_boundaries_integrate_cleanly():
    P = PROPELLANTS["LOX / RP-1 (kerosene)"]
    nz = NozzleGeometry(0.062, 6.0)
    assert simulate_engine(FullEngineConfig(P, nz, valve_ramp=0.0005), n_out=100).t.size > 0
    assert simulate_engine(FullEngineConfig(P, nz, valve_ramp=0.001, throttle_time=0.5, throttle_level=0.5),
                           n_out=250).t.size > 0
    assert simulate_engine(FullEngineConfig(P, nz, valve_open_time=0.1, valve_ramp=0.2,
                                            valve_close_time=0.5, t_end=1.0)).t.size > 0


def test_solve_nozzle_handles_near_unity_expansion_and_matches_nozzle_mass_flow():
    from core.nozzle import nozzle_mass_flow

    g = PROPELLANTS["LOX / RP-1 (kerosene)"].products(2.5)
    nz_tiny = NozzleGeometry(0.05, 1.0 + 1e-10)
    r1t, r2t, *_ = critical_back_pressure_ratios(nz_tiny.expansion_ratio, g.gamma)
    sol_shock = solve_nozzle(1e6, 3000.0, 0.5 * (r1t + r2t) * 1e6, g, nz_tiny)
    assert sol_shock.regime == "Normal shock in nozzle"

    nz = NozzleGeometry(0.05, 10.0)
    assert solve_nozzle(1.0005e5, 3000.0, 1e5, g, nz).mdot == pytest.approx(
        nozzle_mass_flow(1.0005e5, 3000.0, 1e5, g, nz))


def test_vacuum_emptying_conserves_mass_and_matches_comparison_metrics():
    from core.performance import comparison_metrics

    cfg = EngineConfig(gas=GASES["Nitrogen (cold gas)"], nozzle=NozzleGeometry(0.05, 6.0),
                       ambient_pressure=0.0, chamber_volume=0.0001, p_chamber_init=1e4,
                       valve_open_time=0.0, valve_close_time=0.0, t_end=10.0)
    res = simulate(cfg)
    assert validation.chamber_mass_balance(res)["passed"]
    assert validation.chamber_energy_balance(res)["passed"]
    assert res.summary()["Propellant used [kg]"] == pytest.approx(comparison_metrics(res)["Propellant used [kg]"])


def test_steady_chamber_pressure_handles_zero_throttle_and_unchoked_flow():
    nz = NozzleGeometry(0.05, 6.0)
    ng = GASES["Nitrogen (cold gas)"]
    assert steady_chamber_pressure(EngineConfig(gas=ng, nozzle=nz, throttle=0.0, ambient_pressure=1e5)) == 1e5
    p_low = steady_chamber_pressure(EngineConfig(gas=ng, nozzle=nz, mdot_feed=0.01, ambient_pressure=1e5))
    assert p_low > 1e5


def test_dry_fuel_tank_stops_gg_and_unclosed_gg_matches_steady_op():
    from core.engine import steady_operating_point, valve_schedule
    from core.sweep import transient_row

    P = PROPELLANTS["LOX / RP-1 (kerosene)"]
    nz = NozzleGeometry(0.062, 6.0)
    res_dry = simulate_engine(FullEngineConfig(P, nz, turbopump=Turbopump("gas_generator"),
                                               m_fuel_tank0=0.5, m_ox_tank0=50.0, valve_close_time=1.5, t_end=1.8))
    dry_pts = np.where((res_dry.t > 0.5) & (res_dry.t < 1.4) & (res_dry.m_ft < 1e-5))[0]
    assert dry_pts.size > 0
    assert res_dry.mdot_gg[dry_pts[-1]] == 0.0 and res_dry.turbine_power[dry_pts[-1]] == 0.0

    bad_gg = FullEngineConfig(P, nz, turbopump=Turbopump("gas_generator", pressure_ratio=1.05))
    sim_bad, op_bad = simulate_engine(bad_gg), steady_operating_point(bad_gg)
    k = sim_bad.steady_index()
    assert math.isinf(sim_bad.mdot_gg[k]) and math.isinf(op_bad["mdot_gg"])
    assert sim_bad.isp_system[k] == 0.0 and op_bad["isp_system"] == 0.0

    cfg_th = FullEngineConfig(P, nz, valve_open_time=0.05, valve_ramp=0.2,
                              throttle_time=0.3, throttle_level=0.5, valve_close_time=0.8)
    assert not cfg_th.full_stroke(0.35, valve_schedule(cfg_th, 0.35))
    assert math.isnan(transient_row(FullEngineConfig(P, nz, fuel_valve=0.0, ox_valve=0.0))["Rise time to 90% p_c [ms]"])


def test_missions_lock_material_ramps_and_check_mid_burn_transients_and_zero_flow_badges():
    assert not _run_mission("mixture", {"material": "Stainless steel 304", "ox_valve": 0.45}).passed
    assert not _run_mission("kerosene", {"throttle_time": 0.7, "throttle_level": 0.4, "film_fraction": 0.05}).passed
    P = PROPELLANTS["LOX / RP-1 (kerosene)"]
    res0 = simulate_engine(FullEngineConfig(P, NozzleGeometry(0.062, 6.0), fuel_valve=0.0, ox_valve=0.0,
                                            film_fraction=0.10, throttle_time=0.8, climb=(0.0, 30_000.0)))
    assert ach.check_run(res0) == []


def test_subsonic_regularized_nozzle_conserves_energy_and_weak_shock_p0e():
    from core.nozzle import nozzle_mass_flow

    g = PROPELLANTS["LOX / RP-1 (kerosene)"].products(2.5)
    nz = NozzleGeometry(0.05, 10.0)
    for factor in (1.0005, 1.0001, 1.00001):
        p0 = 1e5 * factor
        sol = solve_nozzle(p0, 3000.0, 1e5, g, nz)
        assert sol.mdot == pytest.approx(nozzle_mass_flow(p0, 3000.0, 1e5, g, nz), rel=1e-12)
        assert validation.nozzle_energy_check(p0, 3000.0, 1e5, g, nz)["passed"]
        assert validation.nozzle_mass_check(p0, 3000.0, 1e5, g, nz)["passed"]

    nz_tiny = NozzleGeometry(0.05, 1.0 + 1e-10)
    r1t, r2t, *_ = critical_back_pressure_ratios(nz_tiny.expansion_ratio, g.gamma)
    sol_shock = solve_nozzle(1e6, 3000.0, 0.5 * (r1t + r2t) * 1e6, g, nz_tiny)
    assert sol_shock.p0e <= 1e6


def test_steady_chamber_pressure_accurate_at_low_ambient_pressure():
    from core.nozzle import choked_mass_flux_parameter, nozzle_mass_flow

    g = GASES["Nitrogen (cold gas)"]
    nz = NozzleGeometry(0.05, 6.0)
    r1, *_ = critical_back_pressure_ratios(nz.expansion_ratio, g.gamma)
    G = choked_mass_flux_parameter(g.gamma, g.R)
    pa = 80.0
    mdot_crit = (pa / r1) * nz.At / math.sqrt(300.0) * G
    cfg = EngineConfig(gas=g, nozzle=nz, mdot_feed=0.001 * mdot_crit, T_feed=300.0, ambient_pressure=pa)
    p = steady_chamber_pressure(cfg)
    assert p > pa
    assert nozzle_mass_flow(p, cfg.T_feed, pa, g, nz) == pytest.approx(cfg.mdot_feed, rel=1e-4)
