"""Smoke tests for the Streamlit UI: every page renders and the main buttons run without an exception."""
import logging
import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch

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


def test_game_is_the_default_and_can_reopen_from_the_lab():
    at = AppTest.from_file(APP, default_timeout=300).run()
    _ok(at)
    assert at.session_state["nav"] == "Orbital Frontier"
    assert any("orbital_frontier" in c.proto.component_name for c in at.get("component_instance"))
    at.sidebar.button(key="nav_main_menu").click().run()
    at.sidebar.button(key="nav_orbital_frontier").click().run()
    _ok(at)
    assert at.session_state["nav"] == "Orbital Frontier"


def test_menu_cards_navigate():
    at = _open("Main Menu")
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


# ---------------------------------------------------------------- lab settings, run identity and the top bar
def _top_bar_text(at):
    return " ".join(m.value for m in at.markdown if "tb-" in m.value)


def _notice(at):
    return [w for w in at.warning if "Previous run" in w.value]


def test_lab_settings_survive_navigation_and_top_bar_shows_latest_run():
    at = _open("Free Play · Full Engine Lab")
    at.button(key="fe_go").click().run()
    _ok(at)
    full_thrust = at.session_state["last_full"].thrust.max()
    at.sidebar.button(key="nav_" + _slug("Free Play · Basic Lab")).click().run()
    at.slider(key="fp_mdot").set_value(7.0).run()
    at.button(key="fp_go").click().run()
    _ok(at)
    res = at.session_state["last_basic"]
    assert res.config.mdot_feed == pytest.approx(7.0)
    assert not _notice(at)

    at.sidebar.button(key="nav_" + _slug("Comparison Mode")).click().run()
    at.sidebar.button(key="nav_" + _slug("Free Play · Basic Lab")).click().run()
    _ok(at)
    assert at.slider(key="fp_mdot").value == pytest.approx(7.0)       # restored, not back to 5.0
    assert not _notice(at)                                            # controls still match the displayed run

    bar = _top_bar_text(at)
    assert "Free Play · Basic Lab" in bar and "Full Engine" not in bar
    assert f"{res.thrust.max()/1e3:.2f} kN" in bar
    assert f"{full_thrust/1e3:.2f} kN" not in bar
    assert "Peak thrust" in bar and "Isp at peak thrust" in bar

    at.button(key="fp_save").click().run()
    _ok(at)
    label, saved = at.session_state["saved_runs"][-1]
    assert saved is res and saved.config.mdot_feed == pytest.approx(7.0)
    assert "Free Play · Basic Lab" in _top_bar_text(at)              # saving does not change the header


def test_editing_after_a_run_marks_the_result_as_previous():
    at = _open("Free Play · Basic Lab")
    at.button(key="fp_go").click().run()
    shown = at.session_state["last_basic"]
    at.slider(key="fp_mdot").set_value(9.0).run()
    _ok(at)
    assert _notice(at)
    assert at.session_state["last_basic"] is shown                    # the displayed run is unchanged
    table = at.dataframe[0].value
    row = table[table["Setting (SI units)"] == "mdot_feed"].iloc[0]
    assert row["Changed"] and float(row["That run"]) == pytest.approx(shown.config.mdot_feed)
    assert "Free Play · Basic Lab" in _top_bar_text(at)

    at.button(key="fp_save").click().run()                           # Save stores the displayed run
    assert at.session_state["saved_runs"][-1][1] is shown
    at.button(key="fp_go").click().run()
    _ok(at)
    assert not _notice(at)
    assert at.session_state["last_basic"].config.mdot_feed == pytest.approx(9.0)


def test_basic_and_full_settings_are_independent():
    at = _open("Free Play · Basic Lab")
    at.slider(key="fp_eps").set_value(12.0).run()
    at.sidebar.button(key="nav_" + _slug("Free Play · Full Engine Lab")).click().run()
    at.slider(key="fe_eps").set_value(20.0).run()
    at.sidebar.button(key="nav_" + _slug("Free Play · Basic Lab")).click().run()
    _ok(at)
    assert at.slider(key="fp_eps").value == pytest.approx(12.0)
    at.sidebar.button(key="nav_" + _slug("Free Play · Full Engine Lab")).click().run()
    assert at.slider(key="fe_eps").value == pytest.approx(20.0)


def test_mission_run_becomes_the_top_bar_run():
    at = _open("Free Play · Basic Lab")
    at.button(key="fp_go").click().run()
    at.sidebar.button(key="nav_" + _slug("Mission Mode")).click().run()
    at.button(key="attempt_booster").click().run()
    _ok(at)
    res = at.session_state["last_mission"][1]
    bar = _top_bar_text(at)
    assert "Mission Mode" in bar and f"{res.thrust.max()/1e3:.2f} kN" in bar


def test_basic_preview_is_labelled_adiabatic_with_wall_loss():
    at = _open("Free Play · Basic Lab")
    assert any("Live preview" in c.value for c in at.caption)
    assert not any("Adiabatic estimate" in c.value for c in at.caption)
    at.slider(key="fp_hA").set_value(500.0).run()
    _ok(at)
    assert any("Adiabatic estimate" in c.value and "excluding" in c.value for c in at.caption)
    assert any(m.label == "Thrust (adiabatic est.)" for m in at.metric)


def test_achievements_render_for_light_and_dark_themes():
    for dark in (True, False):
        at = _open("Free Play · Basic Lab")
        at.button(key="fp_go").click().run()
        if not dark:
            at.button(key="top_theme").click().run()
        at.sidebar.button(key="nav_achievements").click().run()
        _ok(at)
        assert at.session_state["light"] is (not dark)
        css = at.get("html")[0].body
        cards = [m.value for m in at.markdown if "ach-card" in m.value]
        assert any("ach-card unlocked" in c for c in cards)
        assert any("ach-card locked" in c for c in cards)
        assert all("#f0fdf4" not in c and "#f8fafc" not in c for c in cards)
        assert ".ach-card.unlocked" in css and ".ach-card.locked" in css
        assert "#f0fdf4" not in css and "#f8fafc" not in css
        if dark:
            assert "#161b26" in css and "#334155" in css and "#34d399" in css
        else:
            assert "#161b26" not in css and "#0284c7" in css and "#15803d" in css and "#22c55e" in css


def test_sweep_table_is_compact_and_aligned():
    import re

    at = _open("Sweep Mode")
    _ok(at)
    table = next(h.body for h in at.get("html") if "lab-tbl compact" in h.body)
    heads = re.findall(r"<th[^>]*>(.*?)</th>", table)
    assert len(heads) == 1 + len(at.multiselect(key="sw_metrics").value)   # the input + the plotted outputs
    at.toggle(key="sw_table_all").set_value(True).run()
    _ok(at)
    table = next(h.body for h in at.get("html") if "lab-tbl compact" in h.body)
    heads = re.findall(r"<th[^>]*>(.*?)</th>", table)
    assert len(heads) > 6 and "Turbine power (kW)" not in heads           # all-zero outputs are left out
    assert any("Hidden because they are zero" in c.value for c in at.caption)
    rows = [re.findall(r"<td[^>]*>(.*?)</td>", r) for r in re.findall(r"<tr>(.*?)</tr>", table)[1:]]
    for j in range(len(heads)):                                          # one number of decimals per column
        decimals = {len(v.split(".")[1]) if "." in v else 0 for v in (r[j] for r in rows) if v not in ("0", "—")}
        assert len(decimals) <= 1, (heads[j], decimals)


def test_investigations_intro_matches_peekable_explanation():
    at = _open("Investigations Lab")
    _ok(at)
    intro = " ".join(m.value for m in at.markdown)
    expected = ("Your first answer counts. You can peek at the full explanation at any time. "
                "It opens automatically when you finish the quiz.")
    assert expected in intro and "unlocks when you finish" not in intro
    exps = [c for t in at.tabs for c in t.children.values()
            if hasattr(c, "proto") and "Full explanation" in getattr(c.proto, "label", "")]
    assert len(exps) == 5
    assert all("(finish the quiz first, or peek)" in e.proto.label and not e.proto.expanded for e in exps)
    assert all(e.children and e.children[0].value.strip() for e in exps)


def test_burn_duration_change_renders_settings_without_width_warning():
    dep_log = logging.getLogger("streamlit.deprecation_util")
    records = []

    class _Keep(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    handler = _Keep()
    dep_log.addHandler(handler)
    try:
        at = _open("Free Play · Basic Lab")
        at.button(key="fp_go").click().run()
        at.slider(key="fp_tb").set_value(5.0).run()
        _ok(at)
    finally:
        dep_log.removeHandler(handler)

    assert _notice(at)
    df = at.dataframe[0].value
    changed = set(df[df["Changed"]]["Setting (SI units)"])
    assert {"valve_close_time", "t_end"} <= changed
    assert not any("use_container_width" in msg for msg in records), records


def _animated(at):
    """Plotly charts on the page that carry animation frames."""
    return [c for c in at.get("plotly_chart") if json.loads(c.proto.spec).get("frames")]


def _frame_ms(chart):
    spec = json.loads(chart.proto.spec)
    return spec["layout"]["updatemenus"][0]["buttons"][0]["args"][1]["frame"]["duration"]


def test_charts_are_ready_to_play_in_labs_missions_comparison_and_sweep():
    at = _open("Free Play · Basic Lab")
    at.button(key="fp_go").click().run()
    _ok(at)
    assert not at.get("toggle") or not [t for t in at.get("toggle") if "Play" in t.label]   # no extra switch
    lab = _animated(at)
    assert len(lab) >= 6                                    # every "Over time" chart + steady vs transient
    assert at.session_state["spd_fp_hist"] == 0.25 and at.session_state["spd_fp_svt"] == 0.25

    at.sidebar.button(key="nav_" + _slug("Mission Mode")).click().run()
    at.button(key="attempt_booster").click().run()
    _ok(at)
    assert len(_animated(at)) >= 5

    at.button(key="ms_booster_save").click().run()
    at.slider(key="ms_boostermdot").set_value(7.0).run()
    at.button(key="attempt_booster").click().run()
    at.button(key="ms_booster_save").click().run()
    at.sidebar.button(key="nav_" + _slug("Comparison Mode")).click().run()
    _ok(at)
    assert len(_animated(at)) == 6

    at.sidebar.button(key="nav_" + _slug("Sweep Mode")).click().run()
    _ok(at)
    spec = json.loads(_animated(at)[0].proto.spec)
    assert len(spec["frames"]) == at.slider(key="sw_n").value           # one frame per operating point


def test_playback_speed_is_set_per_page_and_tab_and_remembered():
    at = _open("Free Play · Basic Lab")
    at.button(key="fp_go").click().run()
    slow = _frame_ms(_animated(at)[0])
    at.radio(key="spd_fp_hist").set_value(1.0).run()             # "Over time" tab of the Basic Lab
    _ok(at)
    fast = _frame_ms(_animated(at)[0])
    assert fast < slow
    assert at.session_state["spd_fp_svt"] == 0.25              # other tab keeps its own speed

    at.sidebar.button(key="nav_" + _slug("Free Play · Full Engine Lab")).click().run()
    at.button(key="fe_go").click().run()
    _ok(at)
    assert at.session_state["spd_fe_hist"] == 0.25             # other page keeps its own speed
    at.sidebar.button(key="nav_" + _slug("Free Play · Basic Lab")).click().run()
    _ok(at)
    assert at.session_state["spd_fp_hist"] == 1.0              # remembered after navigating away


# ---------------------------------------------------------------- theme
def _chart_layout(at):
    return json.loads(at.get("plotly_chart")[0].proto.spec)["layout"]


def test_dark_by_default_and_top_bar_switches_to_a_readable_light_theme():
    cfg = open(os.path.join(ROOT, ".streamlit", "config.toml")).read()
    assert 'base = "dark"' in cfg                                       # dark is the default theme
    at = _open("Free Play · Basic Lab")
    at.button(key="fp_go").click().run()
    assert at.session_state["light"] is False
    assert not any("--lt-bg" in m.value for m in at.markdown)
    dark = _chart_layout(at)
    assert dark["paper_bgcolor"] == "#0e1117" and dark["font"]["color"] == "#e2e8f0"

    at.button(key="top_theme").click().run()                            # top-right switch
    _ok(at)
    assert at.session_state["light"] is True and at.query_params["theme"] == ["light"]
    css = next(m.value for m in at.markdown if "--lt-bg" in m.value)      # light stylesheet is on the page
    assert "[data-testid='stPopoverBody'] button[kind='secondary']".replace("'", '"') in css
    assert "[data-baseweb='popover'] > div, [data-baseweb='popover'] ul, [data-baseweb='menu']".replace("'", '"') in css
    assert "border: none !important" in css
    light = _chart_layout(at)
    assert light["paper_bgcolor"] == "#ffffff" and light["font"]["color"] == "#1e293b"   # charts follow
    at.sidebar.button(key="nav_" + _slug("Validation & Benchmarks")).click().run()
    assert at.session_state["light"] is True                            # the choice holds across pages

    at.button(key="top_theme").click().run()
    assert at.session_state["light"] is False and at.query_params["theme"] == ["dark"]


def test_light_theme_is_restored_from_the_url():
    at = AppTest.from_file(APP, default_timeout=300)
    at.query_params["theme"] = "light"
    at.run()
    _ok(at)
    assert at.session_state["light"] is True


def test_top_bar_uses_persistent_container_across_pages_and_themes():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    ids = []
    for nav_key in ("nav_main_menu", "nav_investigations_lab"):
        at.sidebar.button(key=nav_key).click().run()
        _ok(at)
        assert not at.get("empty")
        top_id = at.main.children[1].proto.id
        assert "card_top_bar" in top_id
        ids.append(top_id)
        at.button(key="top_theme").click().run()
        _ok(at)
        assert not at.get("empty")
        assert at.main.children[1].proto.id == top_id
    assert ids[0] == ids[1]


def test_theme_switch_reuses_3d_scene_geometry():
    import viz.scene3d as scene3d

    at = _open("Free Play · Basic Lab")
    with patch("viz.scene3d.build_scene", wraps=scene3d.build_scene) as spy:
        at.button(key="fp_go").click().run()
        assert spy.call_count == 1
        at.button(key="top_theme").click().run()
        _ok(at)
        at.button(key="top_theme").click().run()
        _ok(at)
        assert spy.call_count == 1


def test_saved_run_label_is_escaped_and_ignite_clears_applied_banner():
    at = _open("Free Play · Full Engine Lab")
    at.button(key="fe_go").click().run()
    at.text_input(key="fe_lbl1").set_value("<img src=x onerror=alert(1)>").run()
    at.button(key="fe_save").click().run()
    assert any("&lt;img src=x onerror=alert(1)&gt;" in m.value for m in at.markdown)
    at.session_state["asm_applied"] = [("Expansion ratio", "6.0", "20.0")]
    at.button(key="fe_go").click().run()
    assert at.session_state["asm_applied"] is None
