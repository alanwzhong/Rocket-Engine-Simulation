"""Regression tests for chart layout, physics consistency, missing data, cooling state, and legend groups."""
from __future__ import annotations

import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import investigations, performance, sweep
from core.cooling import CoolingJacket
from core.engine import simulate_engine
from core.gas import GASES, RP1_PRODUCTS
from core.nozzle import NozzleGeometry
from core.transient import EngineConfig, simulate
from core.turbopump import Turbopump, delivered_power
from viz import diagram, explorer, plots, scene3d


def _short_cfg(**kw):
    return investigations.base_cfg(t_end=0.35, valve_open_time=0.02, valve_close_time=0.25, **kw)


@pytest.mark.parametrize("count", [1, 4, 9, 11, 15, 18])
def test_sweep_figure_handles_small_and_large_selections(count):
    cfg = _short_cfg()
    rows = sweep.run_sweep(cfg, "Expansion ratio Ae/At", [4.0, 8.0, 16.0], transient=True)
    all_metrics = sweep.STEADY_METRICS + sweep.TRANSIENT_METRICS
    metrics = all_metrics[:count]
    limits = {"Max wall temperature [K]": (cfg.jacket.T_wall_limit, "wall limit"),
              "Fuel out of jacket [K]": (cfg.propellant.fuel.T_limit, "fuel limit")}
    fig = plots.sweep_figure(rows, "Expansion ratio Ae/At", metrics, limits)
    assert len(fig.data) == count
    if count > 2:
        nrows = math.ceil(count / 2)
        assert fig.layout.height >= nrows * 200
    for i, m in enumerate(metrics, start=1):
        suffix = "" if i == 1 else str(i)
        yax = fig.layout[f"yaxis{suffix}"]
        assert yax.title.text == plots._label(m)
        if yax.domain is not None:
            assert yax.domain[1] - yax.domain[0] > 0.05
    if count >= 6:
        ann_texts = [a.text for a in fig.layout.annotations]
        assert "wall limit" in ann_texts and "fuel limit" in ann_texts


@pytest.mark.parametrize("cycle,extra", [
    ("gas_generator", {}),
    ("expander", {"propellant": investigations.PROPELLANTS["LOX / Hydrogen"], "pressure_ratio": 1.4}),
])
def test_power_balance_history_matches_delivered_power(cycle, extra):
    prop = extra.pop("propellant", None)
    tp = Turbopump(cycle, mechanical_efficiency=0.85, **extra)
    cfg = _short_cfg(turbopump=tp, **({"propellant": prop} if prop else {}))
    res = simulate_engine(cfg, n_out=80)
    fig = plots.power_balance_history(res)
    traces = {tr.name: tr for tr in fig.data}
    assert "Pumps need" in traces
    delivered_traces = [tr for name, tr in traces.items() if "delivered" in name.lower()]
    assert len(delivered_traces) == 1
    tr = delivered_traces[0]
    expected_kw = np.array([delivered_power(cfg, float(w)) for w in res.turbine_power]) / 1e3
    np.testing.assert_allclose(tr.y, expected_kw, atol=1e-9)
    assert np.max(res.turbine_power / 1e3) > np.max(tr.y)
    assert "kW" in tr.hovertemplate and "η_m" in tr.hovertemplate


def test_inv_expansion_figure_shows_all_observations_and_groups_legends():
    d = investigations.inv_expansion()
    fig = plots.inv_expansion_figure(d)
    finite_isps = [r["isp"] for r in d["rows"] if math.isfinite(r["isp"])]
    lo, hi = fig.layout.yaxis.range
    assert lo <= min(finite_isps)
    assert hi >= max(finite_isps)
    assert not any("below the axis" in (a.text or "") for a in fig.layout.annotations)

    alts = list(dict.fromkeys(r["alt"] for r in d["rows"]))
    for alt in alts:
        group = [tr for tr in fig.data if tr.legendgroup == alt]
        visible = [tr for tr in group if tr.showlegend is not False]
        expected_traces = 3 if (alt in d["best"] and d["best"][alt]["pa_bar"] > 0) else 2
        assert len(group) == expected_traces
        assert len(visible) == 1
        assert "(s)" in fig.layout.yaxis.title.text
        assert "(kN)" in fig.layout.yaxis2.title.text
        assert "%{customdata}" in visible[0].hovertemplate

    sep_traces = [tr for tr in fig.data if "separation risk" in (tr.name or "")]
    assert len(sep_traces) == 1
    assert sep_traces[0].showlegend is not False
    assert sep_traces[0].legendgroup not in alts


def test_energy_comparison_preserves_missing_metrics_and_genuine_zeros():
    basic_res = simulate(EngineConfig(GASES[RP1_PRODUCTS], NozzleGeometry(0.06, 8.0), t_end=0.4,
                                      valve_open_time=0.02, valve_close_time=0.25))
    bare_res = simulate_engine(_short_cfg(cooling="none"), n_out=80)
    regen_res = simulate_engine(_short_cfg(cooling="regen"), n_out=80)
    rows = [performance.comparison_metrics(r) for r in (basic_res, bare_res, regen_res)]
    labels = ["Basic RP-1", "Full bare wall", "Full regen"]
    fig = plots.energy_comparison(rows, labels)

    basic_bar, bare_bar, regen_bar = fig.data
    assert basic_bar.y[2] is None and basic_bar.y[3] is None
    assert basic_bar.text[2] == "" and basic_bar.text[3] == ""
    assert bare_bar.y[3] == 0.0
    assert bare_bar.text[3] == "0.00 MJ"
    assert regen_bar.y[3] > 0.0

    na_anns = [a for a in fig.layout.annotations if a.text == "N/A"]
    assert len(na_anns) == 2


def test_cooling_diagrams_reflect_cooling_mode_and_material():
    regen_inc = _short_cfg(cooling="regen", jacket=CoolingJacket(n_channels=112, material="Inconel 718"))
    bare_inc = _short_cfg(cooling="none", jacket=CoolingJacket(n_channels=112, material="Inconel 718"))
    res_regen = simulate_engine(regen_inc, n_out=60)
    res_bare = simulate_engine(bare_inc, n_out=60)

    sec_regen = plots.jacket_cross_section(regen_inc)
    assert any("112 coolant channels" in (tr.name or "") for tr in sec_regen.data)
    assert any("Inconel 718" in (tr.name or "") for tr in sec_regen.data)

    sec_bare = plots.jacket_cross_section(bare_inc)
    assert not any("coolant channels" in (tr.name or "") for tr in sec_bare.data)
    assert any("cooling off" in (tr.name or "").lower() for tr in sec_bare.data)
    assert "Inconel 718" in (sec_bare.layout.title.text or "")

    k_r = res_regen.steady_index()
    diag_regen = explorer.diagram_jacket(res_regen, k_r)
    texts_regen = " | ".join((a.text or "") for a in diag_regen.layout.annotations)
    assert "Inconel 718" in texts_regen
    assert "copper wall" not in texts_regen.lower()
    assert "fuel in channel" in texts_regen.lower()

    k_b = res_bare.steady_index()
    diag_bare = explorer.diagram_jacket(res_bare, k_b)
    texts_bare = " | ".join((a.text or "") for a in diag_bare.layout.annotations)
    assert "Inconel 718" in texts_bare
    assert "copper wall" not in texts_bare.lower()
    assert "fuel in channel" not in texts_bare.lower()
    assert "coolant film" not in texts_bare.lower()
    assert "cooling off" in (diag_bare.layout.title.text or "").lower()


def test_inv_cooling_figure_uses_shared_legend_groups():
    rows = investigations.inv_cooling()
    fig = plots.inv_cooling_figure(rows)
    for cool in ("regen", "none"):
        group = [tr for tr in fig.data if tr.legendgroup == cool]
        visible = [tr for tr in group if tr.showlegend is not False]
        assert len(group) == 3
        assert len(visible) == 1


# ---------------------------------------------------------------- 3-D player (static checks of the generated page)
def test_scene_player_owns_playback():
    """No Plotly autoplay, and the first frame, slider and readout agree (browser behaviour is checked separately)."""
    import json
    import re

    res = simulate_engine(_short_cfg())
    fig = scene3d.build_scene(res, n_frames=12)
    page = scene3d.player_html(fig)
    names = [s.args[0][0] for s in fig.layout.sliders[0].steps]
    labels = [s.label for s in fig.layout.sliders[0].steps]
    start = fig.layout.sliders[0].active
    # Plotly's to_html autoplay is a Plotly.animate call with a null frame list right after newPlot
    assert "Plotly.animate('scene', null" not in page and 'Plotly.animate("scene", null' not in page
    assert "updatemenus" not in page and '"sliders"' not in page        # the in-figure controls are gone
    assert re.search(rf'id="slider"[^>]*max="{len(names) - 1}"[^>]*value="{start}"', page)
    assert f"let i = {start}," in page
    js_names = json.loads(re.search(r"const NAMES = (\[.*?\]), LABELS", page).group(1))
    js_labels = json.loads(re.search(r"LABELS = (\[.*?\]), FRAME_MS", page).group(1))
    assert js_names == names and js_labels == labels
    assert "r !== run" in page and "r === run" in page                  # a stale frame callback cannot loop twice



# ---------------------------------------------------------------- chart playback through time
def test_add_playback_reveals_curves_and_opens_on_the_full_chart():
    res = simulate_engine(_short_cfg())
    fig = plots.engine_tabs(res)[0][1]
    full_x = np.asarray(fig.data[0].x, dtype=float)
    n_before = len(fig.data)
    plots.add_playback(fig, n_frames=20)
    assert len(fig.frames) == 20
    assert len(fig.data) == n_before + 1                                 # one time cursor for the single subplot
    sizes = [len(f.data[0].x) for f in fig.frames]
    assert sizes == sorted(sizes) and sizes[0] < sizes[-1]                # curves only grow
    assert np.allclose(np.asarray(fig.frames[-1].data[0].x, dtype=float), full_x)   # last frame = still chart
    assert fig.layout.sliders[0].active == len(fig.frames) - 1          # opens on the full chart
    assert fig.layout.xaxis.range is not None and fig.layout.yaxis.range is not None
    labels = [b.label for b in fig.layout.updatemenus[0].buttons]
    assert any("Play" in b for b in labels) and any("Pause" in b for b in labels) and any("Resume" in b for b in labels)
    resume = next(b for b in fig.layout.updatemenus[0].buttons if "Resume" in b.label)
    assert resume.args[1]["fromcurrent"] is True


def test_add_playback_on_sweep_subplots_steps_point_by_point():
    rows = [{"LOX [%]": v, "Isp [s]": 200.0 + v, "Thrust [kN]": v / 5} for v in range(30, 101, 10)]
    fig = plots.sweep_figure(rows, "LOX [%]", ["Isp [s]", "Thrust [kN]"])
    plots.add_playback(fig, values=[r["LOX [%]"] for r in rows], fmt="{:g}")
    assert len(fig.frames) == len(rows)
    assert [len(f.data[0].x) for f in fig.frames] == list(range(1, len(rows) + 1))
    assert sum(t.name == "time cursor" for t in fig.data) == 2           # one cursor per subplot


# ---------------------------------------------------------------- inspect-an-instant schematic
def test_schematic_draws_component_shapes_that_follow_the_instant():
    res = simulate_engine(_short_cfg())
    k_on, k_off = res.steady_index(), len(res.t) - 1
    on, off = diagram.full_schematic(res, k_on), diagram.full_schematic(res, k_off)
    assert not [s for s in on.layout.shapes if s.type == "rect"]           # real outlines, not boxes
    assert sum(s.type == "circle" for s in on.layout.shapes) == 2          # the two pump volutes
    assert on.layout.yaxis.scaleanchor == "x"                              # equal scale keeps shapes true
    dashed = [s for s in on.layout.shapes if s.line.dash == "dash"]
    assert len(dashed) >= 3                                                # tanks + chamber: transient CVs
    fills = lambda f: {s.fillcolor for s in f.layout.shapes}
    assert diagram.FLAME in fills(on) and diagram.FLAME not in fills(off)  # flame and plume only while firing
    assert "#c7f0d8" in fills(on) and "#f6c6c6" in fills(off)             # valves open, then closed
    text = " ".join(a.text for a in on.layout.annotations)
    for name in ("Fuel tank", "Fuel pump", "Cooling jacket", "Injector", "Chamber", "Nozzle", "LOX mixing valve"):
        assert name in text
    basic = diagram.basic_schematic(simulate(EngineConfig(gas=GASES[RP1_PRODUCTS],
                                                          nozzle=NozzleGeometry(0.06, 8.0), mdot_feed=5.0)), 50)
    assert not [s for s in basic.layout.shapes if s.type == "rect"]



def test_scene_player_has_a_light_version():
    import re

    fig = scene3d.build_scene(simulate_engine(_short_cfg()), n_frames=8)
    dark, light = scene3d.player_html(fig), scene3d.player_html(fig, light=True)
    assert "background: #0b1220" in dark and "background: #f4f7fb" in light       # page behind the scene
    assert '"bgcolor":"#0b1220"' in dark and '"bgcolor":"#0b1220"' not in light     # 3-D scene background
    assert '"paper_bgcolor":"#f4f7fb"' in light
    fonts = set(re.findall(r'"font":\{[^}]*"color":"(#[0-9a-f]{6})"', light))
    assert fonts and not fonts & {"#e2e8f0", "#f8fafc", "#f1f5f9"}                 # no pale text on light bg
    assert "Plotly.animate('scene', null" not in light                              # still no autoplay


def test_climb_log_axis_mixture_nan_empty_inv_and_picking_and_replay():
    from viz import replay, workbench

    res = simulate_engine(_short_cfg(climb=(0.0, 20_000.0)))
    fc = plots.add_playback(plots.climb_history(res), [0.1, 0.2])
    assert fc.layout.yaxis2.type == "log"
    assert fc.layout.yaxis2.range[0] < 0 and fc.layout.yaxis2.range[1] < 2
    cursor = next(tr for tr in fc.data if tr.name == "time cursor" and tr.yaxis == "y2")
    assert all(v > 0 for v in cursor.y)

    mr = next(fig for name, fig, _ in plots.engine_tabs(res) if name == "Mixture ratio")
    assert all(math.isfinite(v) for v in mr.layout.yaxis.range)

    assert len(plots.inv_expansion_figure([]).data) >= 1
    assert len(plots.inv_lstar_figure([]).layout.annotations) >= 1

    sc = scene3d.build_scene(res, n_frames=6)
    by_name = {tr.name: tr for tr in sc.data if tr.name}
    for part in ("Wall", "Injector", "Exhaust", "Pumps", "Valves"):
        assert by_name[part].hoverinfo != "skip"

    page = replay.replay_html(replay.replay_from_run(res), light=True)
    assert "Math.max(0, Math.min(1, alt / 100e3))" in page and "Math.abs(R.t[j] - e.t)" in page
    wb = workbench.workbench_html(light=False)
    assert "pointercancel" in wb and "--accent-contrast" in wb
