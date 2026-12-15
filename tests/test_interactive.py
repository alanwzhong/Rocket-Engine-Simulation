"""Engine Explorer workbench, player inputs and telemetry gauges: the rules behind the interactive views."""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.engine import simulate_engine
from core.investigations import base_cfg
from core.transient import EngineConfig, simulate
from core.gas import GASES, RP1_PRODUCTS
from core.nozzle import NozzleGeometry
from game import assembly as asm
from viz import scene3d, workbench

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = os.path.join(ROOT, "app.py")


# ---------------------------------------------------------------- placements
@pytest.mark.parametrize("variant", list(asm.VARIANTS))
def test_every_part_fits_exactly_one_slot(variant):
    fits = [s for s in asm.SLOTS if asm.check_drop(variant, s)[0]]
    assert fits == [asm.PART_TYPES[asm.VARIANTS[variant].part].slot]


def test_invalid_drop_is_rejected_with_a_reason_and_changes_nothing():
    state = asm.new_assembly()
    new, ok, why = asm.place(state, "nz_alt", "pump_bay")
    assert not ok and new is state
    assert "cannot mount on the turbopump bay" in why and "nozzle flange" in why
    assert asm.place(state, "nope", "pump_bay")[1] is False
    assert asm.place(state, "nz_alt", "nope")[1] is False


def test_place_replace_remove_undo_reset():
    s = asm.new_assembly()
    s, ok, msg = asm.place(s, "nz_alt", "nozzle_flange")
    assert ok and s["slots"] == {"nozzle_flange": "nz_alt"} and "Fitted" in msg
    s, ok, msg = asm.place(s, "nz_vac", "nozzle_flange")
    assert ok and s["slots"]["nozzle_flange"] == "nz_vac" and msg.startswith("Replaced")
    s, ok, _ = asm.place(s, "tp_gg", "pump_bay")
    s, ok, _ = asm.undo(s)
    assert ok and s["slots"] == {"nozzle_flange": "nz_vac"}
    s, ok, _ = asm.undo(s)
    assert s["slots"] == {"nozzle_flange": "nz_alt"}
    s, ok, _ = asm.remove(s, "nozzle_flange")
    assert ok and s["slots"] == {}
    s, ok, _ = asm.place(s, "cj_deep", "chamber_wall")
    s, ok, _ = asm.reset(s)
    assert ok and s["slots"] == {} and asm.undo(s)[0]["slots"] == {"chamber_wall": "cj_deep"}
    assert asm.undo(asm.new_assembly())[1] is False


def test_part_settings_go_through_the_slider_limits_and_touch_nothing_else():
    s = asm.place(asm.new_assembly(), "nz_alt", "nozzle_flange")[0]
    s = asm.place(s, "tp_gg", "pump_bay")[0]
    out = asm.assembly_settings(s)
    assert out == {"eps": 20.0, "half": 12.0, "cyc": "gas_generator", "etat": 0.6, "etam": 0.95, "prgg": 20.0,
                   "tin": 900.0}
    for key, value in out.items():                      # every value is a legal slider value
        st_ = asm.FULL_SETTINGS[key]
        assert st_.clamp(value) == value
        if not st_.options:
            assert st_.lo <= value <= st_.hi
    assert asm.FULL_SETTINGS["eps"].clamp(500) == 100.0 and asm.FULL_SETTINGS["nch"].clamp(152) == 150
    with pytest.raises(ValueError):
        asm.FULL_SETTINGS["cyc"].clamp("warp drive")
    rows = asm.changes(out, {"eps": 6.0, "half": 15.0})
    assert ("Expansion ratio Ae/At", "6.0", "20.0") in rows


def test_slider_limits_are_shared_with_the_lab():
    import inspect as ins
    src = open(APP).read()
    for key in ("eps", "fv", "ov", "nch", "wch", "hch", "film", "etat", "etam", "prgg", "tin", "prex", "injf", "injo"):
        assert f'"{key}"' in src
    assert asm.slider_args("full", "eps") == (1.5, 100.0, 0.5)
    assert ins.signature(asm.slider_args)


def test_workbench_page_carries_the_python_reasons():
    cat = workbench.catalogue()
    assert cat["reasons"]["nz_alt|pump_bay"] == asm.check_drop("nz_alt", "pump_bay")[1]
    page = workbench.workbench_html(False)
    assert "rlSend" in page and 'type: "place"' in page and "pointerdown" in page and "keydown" in page


# ---------------------------------------------------------------- player inputs and mission locks
def test_player_inputs_respect_locks_and_limits():
    ok, bad = asm.validate_inputs("full", {"eps": 12.3, "fv": 70, "pf": 3}, locked={"fuel_valve": 0.5})
    assert ok == {"eps": 12.5}
    assert ("fv", "Fuel mixing valve is fixed by this mission.") in bad
    assert any(k == "pf" for k, _ in bad)
    ok, _ = asm.validate_inputs("basic", {"eps": 1000, "thr": -1})
    assert ok == {"eps": 200.0, "thr": 0.0}
    inputs = asm.player_inputs("full", {"eps": 6.0, "fv": 100, "ov": 100}, locked={"ox_valve": 1.0})
    by_key = {x["key"]: x for x in inputs}
    assert by_key["ov"]["locked"] and not by_key["eps"]["locked"] and by_key["eps"]["value"] == 6.0


# ---------------------------------------------------------------- gauges
def _spec(limits, unit="K", digits=0):
    return dict(limits=limits, unit=unit, digits=digits)


def test_gauge_status_text_and_level():
    wall = _spec([("max", 800.0, "wall limit")])
    assert scene3d.gauge_status(wall, 850) == ("bad", "Above wall limit (800 K)")
    assert scene3d.gauge_status(wall, 760)[0] == "warn"
    assert scene3d.gauge_status(wall, 500) == ("ok", "Within wall limit (800 K)")
    thrust = _spec([("min", 15.0, "mission target")], "kN", 1)
    assert scene3d.gauge_status(thrust, 16.0) == ("ok", "Meets mission target (≥ 15.0 kN)")
    assert scene3d.gauge_status(thrust, 9.0)[0] == "warn"
    assert scene3d.gauge_status(_spec([]), 3.0) == ("neutral", "No limit applies")
    for missing in (None, float("nan"), float("inf")):
        assert scene3d.gauge_status(wall, missing) == ("na", "Unavailable")


def test_basic_lab_shows_wall_temperature_as_unavailable():
    res = simulate(EngineConfig(gas=GASES[RP1_PRODUCTS], nozzle=NozzleGeometry(0.06, 8.0), mdot_feed=5.0))
    tele = scene3d.build_scene(res, n_frames=12).layout.meta["telemetry"]
    wall = next(g for g in tele["gauges"] if g["key"] == "wall")
    assert set(wall["text"]) == {"Unavailable"} and set(wall["level"]) == {"na"}
    assert len(tele["t"]) == len(wall["text"])                          # one value per playback frame


def test_full_engine_gauges_follow_one_clock_and_use_real_limits():
    res = simulate_engine(base_cfg(t_end=0.6, valve_open_time=0.02, valve_close_time=0.4))
    fig = scene3d.build_scene(res, n_frames=16, targets={"thrust": ("min", 50.0)})
    tele = fig.layout.meta["telemetry"]
    names = [s.args[0][0] for s in fig.layout.sliders[0].steps]
    assert len(tele["t"]) == len(names)
    assert tele["t"] == [float(res.t[int(n)]) for n in names]           # frame i -> the same instant everywhere
    keys = [g["key"] for g in tele["gauges"]]
    assert keys == ["thrust", "p_c", "isp", "wall", "fuel_in", "prop"]
    wall = tele["gauges"][3]
    assert wall["limits"][0]["value"] == res.config.jacket.T_wall_limit
    thrust = tele["gauges"][0]
    assert all(s.startswith("Below mission target") or s == "Unavailable" for s in thrust["status"])
    assert [e["name"] for e in tele["events"]] == ["Ignition", "Shutdown"]
    page = scene3d.player_html(fig)
    for needle in ('id="restart"', 'id="back"', 'id="fwd"', "set_inputs", "Measured output", "Inputs you can edit"):
        assert needle in page


def test_throttle_change_is_an_event():
    from dataclasses import replace
    cfg = base_cfg(t_end=0.6, valve_open_time=0.02, valve_close_time=0.4)
    res = simulate_engine(replace(cfg, throttle_time=0.2, throttle_level=0.6, valve_ramp=0.02))
    assert [e[0] for e in scene3d.events_for(res)] == ["Ignition", "Throttle change", "Shutdown"]


# ---------------------------------------------------------------- the demo: place a nozzle, apply, run
def _slug(page):
    return "".join(ch if ch.isalnum() else "_" for ch in page.lower())


def test_assembly_applied_to_the_lab_is_shown_and_used_by_the_next_run():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.button(key="nav_" + _slug("Free Play · Full Engine Lab")).click().run()
    at.button(key="fe_go").click().run()
    before = at.session_state["last_full"]
    # what the workbench's Apply does: the parts' settings, queued for the next run (before any widget exists)
    state = asm.place(asm.new_assembly(), "nz_alt", "nozzle_flange")[0]
    at.session_state["_pending_inputs"] = {"fe_" + k: v for k, v in asm.assembly_settings(state).items()}
    at.session_state["exp_view"] = "Assembly workbench"
    at.sidebar.button(key="nav_" + _slug("Engine Explorer")).click().run()
    at.sidebar.button(key="nav_" + _slug("Free Play · Full Engine Lab")).click().run()
    assert not at.exception
    assert at.slider(key="fe_eps").value == 20.0 and at.slider(key="fe_half").value == 12.0
    assert at.slider(key="fe_pf").value == 70.0                          # not controlled by the part: unchanged
    assert any("Previous run" in w.value for w in at.warning)            # the shown run is still the old one
    assert at.session_state["last_full"] is before
    at.button(key="fe_go").click().run()
    cfg = at.session_state["last_full"].config
    assert cfg.nozzle.expansion_ratio == 20.0 and cfg.nozzle.half_angle_div_deg == 12.0
    assert cfg.p_fuel_supply == before.config.p_fuel_supply
    assert not any("Previous run" in w.value for w in at.warning)


def test_cj_deep_fits_and_cools_better_with_higher_pressure_drop():
    from dataclasses import replace
    from core.cooling import CoolingJacket

    base = base_cfg(t_end=0.6, valve_open_time=0.02, valve_close_time=0.4)
    p_deep = asm.assembly_settings(asm.place(asm.new_assembly(), "cj_deep", "chamber_wall")[0])
    j_deep = CoolingJacket(n_channels=p_deep["nch"], channel_width=p_deep["wch"] * 1e-3,
                           channel_height=p_deep["hch"] * 1e-3)
    assert j_deep.fits(base.nozzle.throat_diameter)
    r_std = simulate_engine(base, n_out=80)
    r_deep = simulate_engine(replace(base, jacket=j_deep), n_out=80)
    assert r_deep.T_wg_max[r_deep.full_burn()].max() < r_std.T_wg_max[r_std.full_burn()].max()
    assert r_deep.dp_jacket[r_deep.steady_index()] > r_std.dp_jacket[r_std.steady_index()]


# ---------------------------------------------------------------- review fixes
def test_tank_status_judges_each_tank_on_its_own():
    assert scene3d.tank_status(0.0, 20.0, 40.0, 50.0) == ("bad", "Fuel tank empty")      # plenty of LOX left
    assert scene3d.tank_status(15.0, 20.0, 0.1, 50.0) == ("bad", "LOX tank empty")
    assert scene3d.tank_status(0.0, 20.0, 0.0, 50.0) == ("bad", "Both tanks empty")
    assert scene3d.tank_status(1.5, 20.0, 40.0, 50.0) == ("warn", "Fuel tank below 10%")
    assert scene3d.tank_status(15.0, 20.0, 40.0, 50.0) == ("ok", "Both tanks have propellant")


def test_propellant_gauge_flags_a_dry_fuel_tank():
    from dataclasses import replace
    res = simulate_engine(replace(base_cfg(), m_fuel_tank0=2.0, m_ox_tank0=50.0))   # fuel runs out mid-burn
    tele = scene3d.build_scene(res, n_frames=40).layout.meta["telemetry"]
    prop = next(g for g in tele["gauges"] if g["key"] == "prop")
    assert ("bad", "Fuel tank empty") in set(zip(prop["level"], prop["status"]))
    assert prop["level"][-1] == "bad"


def test_workbench_touch_drag_uses_a_grip_so_cards_still_scroll():
    page = workbench.workbench_html(False)
    assert "touch-action: pan-y" in page and 'class="grip"' in page
    assert 'e.pointerType === "touch" && !e.target.closest(".grip")' in page
    assert "pointercancel" in page


def _tabs_index(at):
    return next(i for i, n in at.main.children.items() if getattr(n, "type", "") == "tab_container")


@pytest.mark.parametrize("page,go", [("Free Play · Basic Lab", "fp_go"), ("Free Play · Full Engine Lab", "fe_go")])
def test_results_keep_their_place_after_a_run(page, go):
    """The run's spinner must not shift the results: a shift remounts the 3-D player on the next rerun."""
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.button(key="nav_" + _slug(page)).click().run()
    at.button(key=go).click().run()
    first = _tabs_index(at)
    at.run()
    assert _tabs_index(at) == first


def test_view_caches_are_bounded_and_keep_one_theme():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.button(key="nav_" + _slug("Free Play · Basic Lab")).click().run()
    at.button(key="fp_go").click().run()
    at.sidebar.button(key="nav_" + _slug("Free Play · Full Engine Lab")).click().run()
    at.button(key="fe_go").click().run()
    at.button(key="top_theme").click().run()                            # light theme from here on
    at.sidebar.button(key="nav_" + _slug("Mission Mode")).click().run()
    at.toggle(key="free_levels").set_value(True).run()
    for level in ("booster", "rcs"):
        at.button(key="lvl_" + level).click().run()
        at.button(key="attempt_" + level).click().run()
        assert not at.exception
    scenes, replays = at.session_state["_scene_cache"], at.session_state["_replay_cache"]
    assert len(scenes) == 3 and list(scenes)[-1] == "ms_rcs"            # the oldest view (Basic Lab) was dropped
    assert "fp" not in scenes
    assert all(list(e["html"]) == [True] for e in scenes.values() if e["html"])   # one theme's page each
    assert len(replays) <= 6


def test_settings_table_follows_the_light_theme():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.button(key="nav_main_menu").click().run()
    at.button(key="top_theme").click().run()
    at.sidebar.button(key="nav_" + _slug("Free Play · Basic Lab")).click().run()
    at.button(key="fp_go").click().run()
    at.slider(key="fp_mdot").set_value(9.0).run()                       # the results become a previous run
    assert not at.exception
    assert len(at.dataframe) == 0                                       # no dark data grid in light mode
    assert any("Setting (SI units)" in h.body and "mdot_feed" in h.body for h in at.get("html"))


def test_workbench_message_is_shown_once():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.session_state["exp_view"] = "Assembly workbench"
    at.session_state["_asm_msg"] = {"ok": True, "text": "Fitted a part."}
    at.sidebar.button(key="nav_" + _slug("Engine Explorer")).click().run()
    assert not at.exception and "_asm_msg" not in at.session_state     # sent to the page once, then dropped


# ---------------------------------------------------------------- Mission Mode: the Spare Parts chapter
from game import campaign, missions  # noqa: E402

SPARE = missions.MISSIONS["spare_parts"]


def _swap(variant):
    """The known passing build with one part swapped for `variant`."""
    slots = dict(SPARE.parts)
    slots[asm.PART_TYPES[asm.VARIANTS[variant].part].slot] = variant
    return missions.run_mission("spare_parts", asm.parts_choices(slots))


def test_parts_map_onto_mission_settings_in_si_units():
    gg = asm.parts_choices({"pump_bay": "tp_gg", "nozzle_flange": "nz_alt", "chamber_wall": "cj_film",
                            "injector_head": "vi_big"})
    assert gg["cycle"] == "gas_generator" and gg["pressure_ratio"] == 20.0        # the GG ratio, not the expander's
    assert gg["expansion_ratio"] == 20.0 and gg["half_angle_div_deg"] == 12.0
    assert gg["film_fraction"] == pytest.approx(0.08) and gg["inj_cda_fuel"] == pytest.approx(80e-6)
    assert gg["channel_width"] == pytest.approx(1.2e-3) and gg["ox_valve"] == pytest.approx(1.0)
    assert asm.parts_choices({"pump_bay": "tp_exp"})["pressure_ratio"] == 1.4
    cfg = missions.mission_config("spare_parts", gg)
    assert cfg.nozzle.half_angle_div_deg == 12.0 and cfg.turbopump.cycle == "gas_generator"
    assert asm.missing_slots({"pump_bay": "tp_gg"}) == [s.name for k, s in asm.SLOTS.items() if k != "pump_bay"]


def test_spare_parts_is_an_expert_chapter_built_from_parts():
    lv = campaign.LEVEL_BY_MISSION["spare_parts"]
    assert lv.tier == "expert" and SPARE.build == "parts" and SPARE.kind == "full"
    order = [lv.mission for lv in campaign.LEVELS]
    assert order.index("spare_parts") == order.index("impossible") - 1
    assert set(SPARE.parts) == set(asm.SLOTS)
    assert all(asm.check_drop(v, s)[0] for s, v in SPARE.parts.items())
    assert SPARE.solution == asm.parts_choices(SPARE.parts)


@pytest.mark.parametrize("variant, fails", [
    ("nz_sea", "Average SYSTEM Isp"),           # flows full at sea level, wastes Isp up high
    ("nz_alt", "No flow separation"),           # over-expanded on the pad: the flow separates
    ("cj_bare", "Hottest wall temperature"),    # no coolant
    ("tp_none", "A turbine drives the pumps"),  # pump pressures imposed: no turbine at all
    ("tp_exp", "Fuel temperature leaving"),     # the turbine runs on jacket heat: the methane gets too hot
    ("vi_throttle", "Thrust at lift-off"),      # less flow, less thrust
])
def test_spare_parts_each_wrong_part_fails_its_own_objective(variant, fails):
    out = _swap(variant)
    assert not out.passed and out.score == 0.0
    assert any(o.name.startswith(fails) and not o.ok for o in out.objectives)


def test_spare_parts_accepts_more_than_one_build():
    assert _swap("cj_std").passed and _swap("cj_film").passed     # the liner is a choice; nozzle and pump are not


def test_spare_parts_mission_is_played_on_the_workbench():
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.button(key="nav_" + _slug("Mission Mode")).click().run()
    at.toggle(key="free_levels").set_value(True).run()
    at.button(key="lvl_spare_parts").click().run()
    assert not at.exception
    assert at.button(key="attempt_spare_parts").disabled                   # every slot must hold a part
    assert not at.get("slider")                                             # no sliders on this chapter
    at.session_state["ms_asm_spare_parts"] = {"slots": dict(SPARE.parts), "history": []}
    at.run()
    at.button(key="attempt_spare_parts").click().run()
    assert not at.exception
    assert at.session_state["cleared"].get("spare_parts", 0) > 0
    key, res, out, _ = at.session_state["last_mission"]
    assert key == "spare_parts" and out.passed and res.config.turbopump.cycle == "gas_generator"


def test_every_home_card_has_a_well_formed_picture():
    import xml.dom.minidom

    from viz import menu_art
    with open(os.path.join(os.path.dirname(__file__), "..", "app.py"), encoding="utf-8") as f:
        src = f.read()
    menu = src[src.index("def page_menu"):src.index("def _flat_settings")]
    assert "menu_art.art_html(page" in menu
    for page in menu_art.ART:
        assert f'"{page}")' in menu, page          # every picture belongs to a card that exists
        xml.dom.minidom.parseString(menu_art.art_svg(page))
        assert menu_art.art_html(page).startswith('<img src="data:image/svg+xml;base64,')
    assert menu_art.art_html("No such page") == ""
