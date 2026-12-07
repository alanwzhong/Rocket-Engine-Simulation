"""
Regression tests for student-facing mission feedback, achievements and charts.

The cases use the educational model and inspect the same result objects and figures the app renders.
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from core.engine import simulate_engine
from core.investigations import base_cfg, inv_mixture_ratio
from core.transient import simulate
from core.turbopump import Turbopump
from game import achievements, assembly, flight_missions, missions, quiz
from tools import run_investigations
from viz import explorer, plots


def test_delivery_explains_why_a_crashed_launch_could_not_release():
    """Report the missing orbit and keep the established pass and fail cases."""
    mission = flight_missions.MISSIONS["delivery"]
    choices = dict(mission.solution, pitch=1.0)
    flight, outcome = flight_missions.fly("delivery", choices)
    assert flight.crashed and not flight.released and not outcome.passed
    orbit = next(o for o in outcome.objectives if o.name == "Orbit reached")
    assert not orbit.ok and "fell back" in orbit.why
    release = next(o for o in outcome.objectives if o.name == "Payload released")
    assert "never reached orbit" in release.why
    assert flight_missions.fly("delivery", mission.solution)[1].passed
    assert not flight_missions.fly("delivery", mission.failing)[1].passed


@pytest.mark.parametrize("key, choices", [
    ("leo", {"pitch": 1.0}),
    ("delivery", {"pitch": 6.75, "alt": 600.0, "release": "At stage-2 cutoff"}),
])
def test_negative_perigee_is_reported_as_suborbital(key, choices):
    """Describe the track in the checklist rather than printing a below-ground altitude."""
    flight, outcome = flight_missions.fly(key, choices)
    orbit = flight.release_orbit if key == "delivery" else flight.orbit
    assert orbit["perigee_km"] < 0
    assert not outcome.passed
    assert any("sub-orbital" in o.actual.lower() for o in outcome.objectives)
    if key == "leo":
        assert "sub-orbital" in flight_missions.summary(flight)["Perigee"].lower()
        assert "stays in low Earth orbit" not in outcome.objectives[1].why


def test_geo_comparison_changes_only_the_launch_site():
    """Keep the plane-change setting identical in both displayed results."""
    mission = flight_missions.MISSIONS["geo"]
    for plan in (flight_missions.defaults("geo"), mission.solution):
        _, alternative = mission.what_if(plan)
        assert [key for key in plan if plan[key] != alternative[key]] == ["site"]


@pytest.mark.parametrize("value", [None, "", float("nan"), float("inf"), -float("inf")])
def test_invalid_player_input_has_a_plain_range_message(value):
    """Reject non-numeric and non-finite input while accepting a valid neighbouring edit."""
    accepted, rejected = assembly.validate_inputs("full", {"eps": value, "ov": 83})
    assert accepted == {"ov": 83}
    assert rejected == [("eps", "Expansion ratio Ae/At must be a number between 1.5 and 100.")]


def test_reset_on_empty_workbench_keeps_undo_history():
    """A no-op after removing the last part must not erase prior edits."""
    start = assembly.place(assembly.new_assembly(), "nz_alt", "nozzle_flange")[0]
    empty = assembly.remove(start, "nozzle_flange")[0]
    result, ok, _ = assembly.reset(empty)
    assert not ok
    assert assembly.undo(result)[0] == start


@pytest.mark.parametrize("key", ["booster", "startup"])
def test_missing_steady_window_reports_a_failed_attempt(key):
    """A run that ends before ignition has no steady-state measurements."""
    res = simulate(missions.mission_config(key, {"t_end": 0.04}))
    assert not missions.steady_window(res).any()
    outcome = missions.MISSIONS[key].evaluate(res)
    assert not outcome.passed
    assert "no steady" in outcome.score_text.lower()


@pytest.fixture(scope="module")
def no_flow_run():
    """Run with both mixing valves closed."""
    return simulate_engine(base_cfg(fuel_valve=0.0, ox_valve=0.0))


def test_mixture_without_flow_reports_no_measurement(no_flow_run):
    """A non-firing engine has neither an O/F diagnosis nor measured burn temperatures."""
    outcome = missions.MISSIONS["mixture"].evaluate(no_flow_run)
    assert not outcome.passed and "unavailable" in outcome.score_text.lower()
    assert "too oxidizer-rich" not in " ".join(outcome.tips)
    wall = next(o for o in outcome.objectives if o.name == "Hottest wall temperature")
    assert not wall.ok and wall.actual == "Unavailable"


def test_infeasible_gas_generator_cannot_pass_final_mission_or_earn_badge():
    """An engine with no feasible pump power cannot earn credit for a closed cycle."""
    mission = missions.MISSIONS["impossible"]
    config = missions.mission_config("impossible", dict(mission.solution, turbine_efficiency=0.01))
    res = simulate_engine(config)
    assert any("cannot close the power balance" in w for w in res.warnings)
    assert "turbine" not in achievements.check_run(res)
    outcome = mission.evaluate(res)
    assert not outcome.passed
    assert not next(o for o in outcome.objectives if "power balance" in o.name).ok


def test_throttle_badge_requires_a_change():
    """An event configured at 100% leaves the valve stroke unchanged."""
    cfg = base_cfg(throttle_time=0.3, throttle_level=1.0)
    assert "throttle" not in achievements.check_run(simulate_engine(cfg))


def test_quiz_does_not_claim_the_sweep_cannot_reach_an_already_reached_mixture_ratio():
    """Skip the reach question if the valve sweep reaches or exceeds the map optimum."""
    data = inv_mixture_ratio()
    data["best_isp_of"] = data["valve_sweep"][-1]["of"] - 0.1
    name = "1 · Mixture ratio (O/F)"
    assert "inv1-reach" not in {q.qid for q in quiz.questions(name, data)}


def test_sweep_playback_keeps_only_its_own_reference_limit_in_each_panel():
    """Fixing a subplot's animation range must include its limit line."""
    rows = [{"Setting": i, "Temperature [K]": 700 + i, "Force [kN]": 20 + i} for i in range(3)]
    fig = plots.sweep_figure(rows, "Setting", ["Temperature [K]", "Force [kN]"],
                             {"Temperature [K]": (800, "Wall limit")})
    plots.add_playback(fig)
    assert fig.layout.yaxis.range[1] > 800
    assert fig.layout.yaxis2.range[1] < 30


@pytest.mark.parametrize("draw", [explorer.diagram_chamber, explorer.diagram_nozzle, explorer.diagram_exhaust])
def test_explorer_explains_no_flow(no_flow_run, draw):
    """The explanation at a no-flow instant describes that state."""
    figure = draw(no_flow_run, no_flow_run.steady_index())
    text = " ".join(a.text for a in figure.layout.annotations)
    assert "no flow" in text.lower()
    assert "you are here" not in text and "M = 1 (choked)" not in text and "chamber fills in" not in text


def test_report_grid_study_uses_steady_pressure_instead_of_startup_peak(monkeypatch):
    """Identical pressure peaks can hide differences between the steady samples."""
    def run(config, **kwargs):
        if "n_out" not in kwargs:
            return simulate_engine(config, **kwargs)
        steady = 90.0 if kwargs["n_out"] == 200 else 100.0
        return SimpleNamespace(p_c=np.array([110.0, steady]), steady_index=lambda: 1)

    monkeypatch.setattr(run_investigations, "simulate_engine", run)
    rows = run_investigations.validation_all()["solver"]
    grid = next(row for row in rows if "output points" in row["case"])
    assert grid["rel_error"] == pytest.approx(0.1)
