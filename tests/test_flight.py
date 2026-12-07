"""Flight model (core.flight), Flight Missions (game.flight_missions) and the Launch Replay data."""
from __future__ import annotations

import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import flight
from core.engine import simulate_engine
from core.investigations import base_cfg
from game import flight_missions as fm
from viz import replay

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = os.path.join(ROOT, "app.py")


# ---------------------------------------------------------------- orbital mechanics
def test_elements_of_a_circular_orbit():
    r = flight.R_EARTH + 400e3
    el = flight.orbit_elements([r, 0.0], [0.0, math.sqrt(flight.MU / r)])
    assert el["e"] < 1e-12 and el["perigee_km"] == pytest.approx(400.0) and el["apogee_km"] == pytest.approx(400.0)
    assert el["period"] == pytest.approx(2 * math.pi * math.sqrt(r ** 3 / flight.MU))


def test_geostationary_radius_has_a_sidereal_day_period():
    assert flight.GEO_RADIUS / 1e3 == pytest.approx(42164, abs=1)
    assert flight.SIDEREAL_DAY == pytest.approx(86164.09, abs=0.05)


def test_kepler_coast_conserves_energy_and_reaches_apoapsis():
    r0 = flight.R_EARTH + 300e3
    v0 = math.sqrt(flight.MU / r0) * 1.05
    pts = flight.coast([r0, 0.0], [0.0, v0], nu_end=math.pi)
    energy = [float(np.dot(v, v)) / 2 - flight.MU / float(np.hypot(*p)) for _, p, v in pts]
    assert max(energy) - min(energy) < 1e-6 * abs(energy[0])
    ra = flight.orbit_elements([r0, 0.0], [0.0, v0])["ra"]
    assert float(np.hypot(*pts[-1][1])) == pytest.approx(ra, rel=1e-9)
    times = [t for t, _, _ in pts]
    assert times == sorted(times)


def test_flight_returns_timestamped_states_and_events():
    fr, _ = fm.fly("leo", fm.MISSIONS["leo"].solution)
    n = fr.t.size
    assert all(a.size == n for a in (fr.x, fr.y, fr.altitude, fr.speed, fr.thrust, fr.mass, fr.downrange))
    assert np.all(np.diff(fr.t) >= 0)
    names = [e[0] for e in fr.events]
    assert names[0] == "Lift-off" and any(n_.startswith("Stage 2 cutoff") for n_ in names)
    assert any(n_.startswith("Orbit insertion") for n_ in names)


def test_one_choice_changes_the_computed_orbit():
    good, _ = fm.fly("leo", {"pitch": 10.0, "alt": 300.0})
    steep, _ = fm.fly("leo", {"pitch": 4.0, "alt": 300.0})
    assert good.orbit["perigee_km"] == pytest.approx(300.0, abs=2)
    assert steep.orbit["perigee_km"] < 0 and steep.crashed


# ---------------------------------------------------------------- missions: known passing and failing cases
@pytest.mark.parametrize("key", list(fm.MISSIONS))
def test_known_passing_and_failing_cases(key):
    m = fm.MISSIONS[key]
    _, ok = fm.fly(key, m.solution)
    _, bad = fm.fly(key, m.failing)
    assert ok.passed and ok.score > 0
    assert not bad.passed and bad.score == 0
    for o in ok.objectives + bad.objectives:      # every objective: target, achieved value and why
        assert o.target and o.actual and o.why


def test_geo_checks_circular_equatorial_and_sidereal_period():
    fr, out = fm.fly("geo", fm.MISSIONS["geo"].solution)
    assert fr.orbit["e"] <= fm.GEO_E_MAX and fr.orbit["inclination_deg"] <= fm.GEO_INC_MAX
    assert abs(fr.orbit["period"] - flight.SIDEREAL_DAY) / flight.SIDEREAL_DAY <= fm.GEO_PERIOD_TOL
    # right radius but inclined (no plane change from Cape Canaveral): fails on inclination only
    fr2, out2 = fm.fly("geo", {"site": "Cape Canaveral (28.5° N)", "apogee": 35786.0, "plane": 0.0})
    oks = {o.name: o.ok for o in out2.objectives}
    assert oks == {"Near-circular": True, "Period matches Earth's rotation": True, "Equatorial": False}
    # equatorial and circular but at the wrong height: fails on the period
    _, out3 = fm.fly("geo", {"site": "Equator (0°)", "apogee": 30000.0, "plane": 0.0})
    assert [o.ok for o in out3.objectives] == [True, False, True]


def test_payload_must_be_released_in_the_target_orbit():
    fr, out = fm.fly("delivery", {"pitch": 10.0, "alt": 600.0, "release": "Do not release"})
    assert not out.passed and out.objectives[0].name == "Payload released" and not fr.released
    fr, out = fm.fly("delivery", fm.MISSIONS["delivery"].solution)
    assert fr.released and any(e[0].startswith("Payload released") for e in fr.events)
    assert fm.DELIVERY_LO <= fr.release_orbit["perigee_km"] <= fm.DELIVERY_HI


def test_scoring_checklist_and_replay_read_one_flight_result():
    fr, out = fm.fly("leo", fm.MISSIONS["leo"].solution)
    data = replay.replay_from_flight(fr, dict(title="x", ok=out.passed))
    assert data["mode"] == "flight" and data["orbit"]["R"] == pytest.approx(flight.R_EARTH / 1e3)
    assert [e["name"] for e in data["events"]] == [e[0] for e in fr.events]
    k = len(data["t"]) - 1
    assert data["t"][k] == pytest.approx(fr.t[-1], abs=1e-3)
    assert data["alt"][k] == pytest.approx(fr.altitude[-1], abs=1)
    assert out.objectives[0].actual == f"{fr.orbit['perigee_km']:,.0f} km"


# ---------------------------------------------------------------- launch replay of engine runs
def test_replay_of_a_climb_is_a_prescribed_ascent():
    from dataclasses import replace
    cfg = replace(base_cfg(t_end=0.6, valve_open_time=0.02, valve_close_time=0.4), climb=(0.0, 20_000.0))
    res = simulate_engine(cfg)
    data = replay.replay_from_run(res, dict(title="NOT YET", ok=False))
    assert data["mode"] == "ascent" and data["label"] == "Prescribed ascent"
    assert "not a trajectory" in data["note"]
    i = len(data["t"]) // 2
    k = int(np.searchsorted(res.t, data["t"][i] - 1e-9))
    assert data["alt"][i] == pytest.approx(res.altitude[k], abs=1)      # replay altitude = the recorded climb
    alt_read = next(r for r in data["readouts"] if r["key"] == "alt")
    assert alt_read["v"][i] == pytest.approx(res.altitude[k] / 1e3, abs=0.01)
    assert data["status"]["title"] == "NOT YET" and data["final"].startswith("Shutdown")
    page = replay.replay_html(data, light=True)
    assert "Prescribed ascent" in page and "replayIndex" in page


def test_replay_without_a_flight_profile_is_a_test_stand():
    res = simulate_engine(base_cfg(t_end=0.6, valve_open_time=0.02, valve_close_time=0.4))
    data = replay.replay_from_run(res)
    assert data["mode"] == "stand" and data["label"] == "Test stand" and set(data["alt"]) == {0.0}


# ---------------------------------------------------------------- the track in the app
def _slug(page):
    return "".join(ch if ch.isalnum() else "_" for ch in page.lower())


def test_flight_track_in_mission_mode_keeps_campaign_progress_separate():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.button(key="nav_" + _slug("Mission Mode")).click().run()
    at.radio(key="ms_track").set_value("Flight Missions (optional)").run()
    assert not at.exception
    at.slider(key="fm_leo_pitch").set_value(10.0).run()
    at.button(key="fm_launch_leo").click().run()
    assert not at.exception
    assert any("MISSION COMPLETE" in s.value for s in at.success)
    assert at.session_state["flight_cleared"]["leo"] > 0
    assert at.session_state["cleared"] == {}                            # the campaign is untouched
    at.button(key="fm_pick_geo").click().run()
    at.button(key="fm_launch_geo").click().run()                        # defaults: Cape, 30,000 km, no plane change
    assert not at.exception and any("NOT YET" in e.value for e in at.error)
    assert "geo" not in at.session_state["flight_cleared"]


def test_kepler_high_eccentricity_kick_release_and_target_radius():
    r0 = np.array([flight.R_EARTH + 200e3, 0.0])
    v0 = np.array([0.0, math.sqrt(flight.MU / float(np.hypot(*r0)) * 1.999)])
    pts = flight.coast(r0, v0, dt_max=5000.0, n=100)
    assert all(np.all(np.isfinite(p)) and np.all(np.isfinite(v)) for _, p, v in pts)

    fr_k = flight.simulate_flight(
        flight.Vehicle(fm.MEDIUM, 1200.0, kick=fm.KICK),
        flight.FlightPlan(pitch_kick_deg=10.0, target_apoapsis_km=250.0, latitude_deg=5.2,
                          transfer_apogee_km=35786.0, plane_change_deg=5.2, release="orbit"))
    assert fr_k.released and fr_k.release_orbit["apogee_km"] == pytest.approx(35786.0, abs=10.0)

    fr_leo, _ = fm.fly("leo", fm.MISSIONS["leo"].solution)
    assert fr_leo.target_radius == pytest.approx(flight.R_EARTH + 300e3)
    _, out_none = fm.fly("delivery", {"pitch": 10.0, "alt": 600.0, "release": "Do not release"})
    assert out_none.score_text


def test_flight_mission_pass_updates_top_card_immediately():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.button(key="nav_" + _slug("Mission Mode")).click().run()
    at.radio(key="ms_track").set_value("Flight Missions (optional)").run()
    at.slider(key="fm_leo_pitch").set_value(10.0).run()
    at.button(key="fm_launch_leo").click().run()
    assert at.button(key="fm_pick_leo").label.startswith("Best ")


# ---------------------------------------------------------------- audit regressions
def test_kepler_near_circular_apoapsis_and_near_parabolic_bounds():
    r0 = flight.R_EARTH + 400e3
    vc = math.sqrt(flight.MU / r0)

    # Near-circular (e ~ 1e-7): energy conserved, monotonic times, initial state recovered.
    r_nc = np.array([r0 * math.cos(0.7), r0 * math.sin(0.7)])
    v_nc = vc * (1.0 - 5e-8) * np.array([-math.sin(0.7), math.cos(0.7)])
    el_nc = flight.orbit_elements(r_nc, v_nc)
    assert 5e-8 < el_nc["e"] < 2e-7
    for pts in (flight.coast(r_nc, v_nc, nu_end=math.pi), flight.coast(r_nc, v_nc, dt_max=el_nc["period"])):
        ts = [t for t, _, _ in pts]
        E = [0.5 * float(np.dot(vv, vv)) - flight.MU / float(np.hypot(*pp)) for _, pp, vv in pts]
        assert all(b > a for a, b in zip(ts, ts[1:]))
        assert max(E) - min(E) < 1e-12 * abs(E[0])
        assert float(np.hypot(*(pts[0][1] - r_nc))) < 1e-4

    # Starting exactly at apoapsis (nu = pi): both nu_end and dt_max coast monotonically.
    el_e = flight.orbit_elements([r0, 0.0], [0.0, vc * 1.2])
    p_ap, v_ap = flight._state_at(el_e, math.pi)
    for pts in (flight.coast(p_ap, v_ap, nu_end=math.pi), flight.coast(p_ap, v_ap, dt_max=el_e["period"])):
        ts = [t for t, _, _ in pts]
        E = [0.5 * float(np.dot(vv, vv)) - flight.MU / float(np.hypot(*pp)) for _, pp, vv in pts]
        assert ts[0] == 0.0 and ts[-1] == pytest.approx(el_e["period"], rel=1e-9)
        assert all(b > a for a, b in zip(ts, ts[1:]))
        assert max(E) - min(E) < 1e-12 * abs(E[0])

    # Near-parabolic rounding (eps >= 0 with e < 1): coast() must not raise math domain error.
    r_p0 = flight.R_EARTH + 200e3
    v_esc = math.sqrt(2 * flight.MU / r_p0)
    rng = np.random.default_rng(7)
    for _ in range(2000):
        th = float(rng.uniform(-math.pi, math.pi))
        ang = float(rng.uniform(-0.5, 0.5))
        rr = np.array([r_p0 * math.cos(th), r_p0 * math.sin(th)])
        vv = (v_esc + float(rng.uniform(-5e-12, 5e-12))) * np.array([-math.sin(th + ang), math.cos(th + ang)])
        el_p = flight.orbit_elements(rr, vv)
        if el_p["bound"]:
            pts = flight.coast(rr, vv, dt_max=100.0)
            assert len(pts) > 1
        else:
            with pytest.raises(ValueError):
                flight.coast(rr, vv, dt_max=100.0)


def test_plane_change_vector_formula_and_dv_left_after_release():
    fr_geo, _ = fm.fly("geo", fm.MISSIONS["geo"].solution)
    t_ap = next(t for name, t in fr_geo.events if name == "Transfer apogee")
    i_ap = int(np.searchsorted(fr_geo.t, t_ap, side="left"))
    va, m_before = float(fr_geo.speed[i_ap]), float(fr_geo.mass[i_ap])
    ra = flight.R_EARTH + float(fr_geo.altitude[i_ap])
    vc = math.sqrt(flight.MU / ra)
    di = math.radians(5.2)
    dv_expected = math.sqrt(va * va + vc * vc - 2.0 * va * vc * math.cos(di))
    assert fr_geo.speed[i_ap + 1] == pytest.approx(vc, rel=1e-9)
    assert fr_geo.orbit["inclination_deg"] == pytest.approx(0.0, abs=1e-9)
    m_after = float(fr_geo.mass[i_ap + 1])
    assert flight.rocket_dv(fm.KICK, m_before, m_before - m_after) == pytest.approx(dv_expected, rel=1e-9)

    fr_k = flight.simulate_flight(
        flight.Vehicle(fm.MEDIUM, 1200.0, kick=fm.KICK),
        flight.FlightPlan(pitch_kick_deg=10.0, target_apoapsis_km=250.0, latitude_deg=5.2,
                          transfer_apogee_km=35786.0, plane_change_deg=5.2, release="orbit"))
    # Post-release dv_left uses post-release stage mass (no payload), matching fr_k.mass[-1].
    prop_rem = fr_k.mass[-1] - fm.KICK.m_dry
    assert fr_k.dv_left == pytest.approx(flight.rocket_dv(fm.KICK, fr_k.mass[-1], prop_rem), rel=1e-9)

    # Delivery (no kick stage) also computes dv_left from post-release stage mass.
    fr_d, _ = fm.fly("delivery", fm.MISSIONS["delivery"].solution)
    s2 = fm.SMALL[1]
    assert fr_d.dv_left == pytest.approx(flight.rocket_dv(s2, fr_d.mass[-1], fr_d.mass[-1] - s2.m_dry), rel=1e-9)

    # Negative plane_change_deg must not increase inclination.
    fr_neg = flight.simulate_flight(
        flight.Vehicle(fm.MEDIUM, 1200.0, kick=fm.KICK),
        flight.FlightPlan(pitch_kick_deg=10.0, target_apoapsis_km=250.0, latitude_deg=5.2,
                          transfer_apogee_km=35786.0, plane_change_deg=-5.0))
    assert fr_neg.orbit["inclination_deg"] == pytest.approx(5.2)


def test_hyperbolic_and_extreme_flight_plans_do_not_raise():
    # Huge transfer apogee pushes kick stage to escape velocity: must not crash in coast().
    fr_hyp = flight.simulate_flight(
        flight.Vehicle(fm.MEDIUM, 1200.0, kick=fm.KICK),
        flight.FlightPlan(pitch_kick_deg=10.0, target_apoapsis_km=250.0, transfer_apogee_km=1e20))
    assert not fr_hyp.orbit["bound"] and fr_hyp.t.size > 0

    # Negative transfer apogee / target apoapsis must not raise math domain error in sqrt.
    fr_neg_ap = flight.simulate_flight(
        flight.Vehicle(fm.MEDIUM, 1200.0, kick=fm.KICK),
        flight.FlightPlan(pitch_kick_deg=10.0, target_apoapsis_km=250.0, transfer_apogee_km=-15000.0))
    assert fr_neg_ap.t.size > 0

    # Sub-orbital cutoff with release="orbit" must not release "in the target orbit" before re-entry.
    fr_sub, out_sub = fm.fly("delivery", {"pitch": 6.6, "alt": 600.0, "release": "After reaching the target orbit"})
    assert fr_sub.crashed and not fr_sub.released and not out_sub.passed

    # Ascent crash reports zero remaining dv_left.
    fr_crash = flight.simulate_flight(flight.Vehicle(fm.SMALL, 3000.0), flight.FlightPlan(pitch_kick_deg=85.0))
    assert fr_crash.crashed and fr_crash.dv_left == 0.0
