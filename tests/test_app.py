"""Smoke tests for the Streamlit UI: every page renders and the main buttons run without an exception."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = os.path.join(ROOT, "app.py")


def _slug(page):
    return "".join(ch if ch.isalnum() else "_" for ch in page.lower())


def _open(page):
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.button(key="nav_" + _slug(page)).click().run()
    return at


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


@pytest.mark.parametrize("page", ["Main Menu", "Assumptions", "Comparison Mode", "Sweep Mode", "Mission Mode",
                                  "Investigations Lab", "Validation & Benchmarks", "Achievements",
                                  "Engine Explorer"])
def test_page_renders(page):
    _ok(_open(page))


def test_menu_cards_navigate():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.button(key="menu_Mission Mode").click().run()
    _ok(at)
    assert at.session_state["nav"] == "Mission Mode"


def test_basic_lab_runs_and_offers_downloads():
    at = _open("Free Play · Basic Lab")
    assert any(m.label == "Thrust" for m in at.metric)          # live preview before running
    at.button(key="fp_go").click().run()
    _ok(at)
    assert len(at.get("download_button")) == 2


@pytest.mark.parametrize("cycle", ["none", "gas_generator", "expander"])
def test_full_engine_runs_each_power_cycle(cycle):
    at = _open("Free Play · Full Engine Lab")
    at.selectbox(key="fe_cyc").set_value(cycle).run()
    at.selectbox(key="fe_pa").set_value("Climb during the burn (standard atmosphere)").run()
    at.button(key="fe_go").click().run()
    _ok(at)


def test_validation_page_suites_all_pass():
    at = _open("Validation & Benchmarks")
    at.button(key="val_cons").click().run()
    _ok(at)
    assert at.success and not at.error, [e.value for e in at.error]
    at.button(key="val_full").click().run()
    at.button(key="val_basic").click().run()
    _ok(at)


def test_throttle_event_runs():
    at = _open("Free Play · Full Engine Lab")
    at.checkbox(key="fe_thr_on").check().run()
    at.button(key="fe_go").click().run()
    _ok(at)


def test_campaign_unlocks_next_chapter_and_saves_attempts():
    at = _open("Mission Mode")
    assert at.button(key="lvl_rcs").disabled                    # chapter 2 locked at the start
    at.slider(key="ms_booster" + "mdot").set_value(7.0).run()
    at.slider(key="ms_booster" + "eps").set_value(6.0).run()
    at.button(key="attempt_booster").click().run()
    _ok(at)
    assert at.success, "the known solution should clear chapter 1"
    assert not at.button(key="lvl_rcs").disabled                # chapter 2 now unlocked
    at.button(key="ms_booster_save").click().run()
    _ok(at)


def test_instructor_mode_opens_every_chapter():
    at = _open("Mission Mode")
    at.toggle(key="free_levels").set_value(True).run()
    at.button(key="lvl_impossible").click().run()
    _ok(at)
    assert not at.button(key="lvl_impossible").disabled


def test_quiz_scores_correct_answers():
    from game import quiz
    from core.investigations import INVESTIGATIONS
    name = next(iter(INVESTIGATIONS))
    q = quiz.questions(name, INVESTIGATIONS[name]())[0]
    at = _open("Investigations Lab")
    at.radio(key="quiz_" + q.qid).set_value(q.answer).run()
    at.button(key="quizbtn_" + q.qid).click().run()
    _ok(at)
    assert any("Correct" in s.value for s in at.success)


def test_achievements_unlock_from_free_play_and_show_on_their_page():
    at = _open("Free Play · Basic Lab")
    at.button(key="fp_go").click().run()
    _ok(at)
    assert "first_light" in at.session_state["achievements"]
    assert at.session_state["achievements"]["first_light"]["where"] == "Free Play · Basic Lab"
    at.button(key="top_ach").click().run()          # top-bar "Badges" panel
    _ok(at)
    assert at.session_state["nav"] == "Achievements"


def test_achievements_unlock_from_mission_mode():
    at = _open("Mission Mode")
    at.slider(key="ms_boostermdot").set_value(7.0).run()
    at.slider(key="ms_boostereps").set_value(6.0).run()
    at.button(key="attempt_booster").click().run()
    _ok(at)
    got = at.session_state["achievements"]
    assert got["first_light"]["where"].startswith("Mission Mode")
    assert "first_try" in got                                   # cleared chapter 1 on attempt 1


def test_engine_explorer_shows_every_component():
    at = _open("Engine Explorer")
    for part in ["Propellant tanks", "Pumps", "Valves & injector", "Cooling jacket", "Combustion chamber", "Nozzle",
                 "Turbopump", "Exhaust & atmosphere"]:
        at.button_group(key="exp_part").set_value([part]).run()   # the segmented control is a button group
        _ok(at)
        assert any(part in m.value for m in at.markdown)


def test_top_bar_saved_runs_panel():
    at = _open("Free Play · Full Engine Lab")
    at.button(key="fe_go").click().run()
    at.button(key="fe_save").click().run()
    _ok(at)
    assert len(at.session_state["saved_runs"]) == 1
    at.button(key="top_rm_0").click().run()                 # remove it from the top-bar panel
    _ok(at)
    assert len(at.session_state["saved_runs"]) == 0
