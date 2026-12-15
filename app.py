"""
AME 310 Virtual Thermodynamics Lab -- Rocket Engine & Nozzle Simulator
Run with:   streamlit run app.py

UI layer only. All thermodynamics lives in core/; missions in game/; drawings in viz/.
"""
from __future__ import annotations

import hashlib
import html
import inspect
import itertools
import json
from dataclasses import fields, is_dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from streamlit.delta_generator import DeltaGenerator

from core.gas import GASES, RP1_PRODUCTS
from core.nozzle import NozzleGeometry, nozzle_profile, solve_nozzle
from core.transient import EngineConfig, simulate, steady_chamber_pressure
from core.combustion import PROPELLANTS
from core.cooling import CoolingJacket, WALL_MATERIALS
from core.engine import FullEngineConfig, simulate_engine, steady_operating_point
from core.turbopump import Turbopump, CYCLES, DRIVE_GASES
from core.atmosphere import pressure as atm_pressure
from core import validation, performance, export, sweep, investigations
from core.turbopump import delivered_power
from game.missions import GAUGE_TARGETS, MISSIONS, mission_config
from game.test_stand import CATALOG, fire_engine, launch_ratings
from game import campaign, quiz, achievements as ach, assembly as asm, flight_missions as fm
from viz import plots, diagram, scene3d, explorer as xview, workbench, replay, menu_art

st.set_page_config(page_title="Orbital Frontier · Rocket Lab", layout="wide")

AMBIENT_PRESETS = {f"{lab} ({atm_pressure(h)/1e5:.3f} bar)": atm_pressure(h)
                   for lab, h in [("Sea level", 0.0), ("5 km", 5000.0), ("10 km", 10000.0), ("20 km", 20000.0)]}
AMBIENT_PRESETS["Vacuum"] = 0.0
CLIMB = "Climb during the burn (standard atmosphere)"

ss = st.session_state
ss.setdefault("saved_runs", [])   # list of (label, result)
ss.setdefault("last_basic", None)
ss.setdefault("last_full", None)
ss.setdefault("last_mission", None)

# Theme: dark by default (.streamlit/config.toml). A custom theme hides Streamlit's own light/dark menu, so the top
# bar has a switch; light mode is this app's own stylesheet (LIGHT_STYLE). ?theme=light in the URL keeps the choice
# across a browser reload.
if "light" not in ss:
    ss.light = st.query_params.get("theme") == "light"


_CARDS = itertools.count()          # restarts on every script run, so card keys are stable for a page


def card_key():
    """Key for a bordered section: Streamlit gives it the class st-key-card_N, which the light theme styles."""
    return f"card_{next(_CARDS)}"


def _page_bg(fig):
    """
    Give a Plotly figure an explicit background, text colour and font. Streamlit fills in whatever a figure leaves
    to its template from its own (dark) base theme, which would put light-theme charts on a dark card with
    near-white text.
    """
    if isinstance(fig, go.Figure):
        light = ss.get("light")
        bg, ink = ("#ffffff", "#1e293b") if light else ("#0e1117", "#e2e8f0")
        fig.update_layout(paper_bgcolor=fig.layout.paper_bgcolor or bg, plot_bgcolor=fig.layout.plot_bgcolor or bg,
                          font=dict(color=fig.layout.font.color or ink, family=fig.layout.font.family or plots.FONT))
    return fig


if not getattr(DeltaGenerator.plotly_chart, "_page_bg", False):     # wrap once per server process
    _plotly_chart = DeltaGenerator.plotly_chart

    def _themed_plotly_chart(self, figure_or_data, *args, **kwargs):
        return _plotly_chart(self, _page_bg(figure_or_data), *args, **kwargs)

    _themed_plotly_chart._page_bg = True
    DeltaGenerator.plotly_chart = _themed_plotly_chart
st.plotly_chart = partial(DeltaGenerator.plotly_chart, st._main)   # st.plotly_chart is bound at import time


# Streamlit's own theme picker (menu -> Settings) saves a choice in the browser that overrides this app's theme:
# a saved "Light" made the app's dark mode render light, a saved "Dark" gave Streamlit's red-accent preset. This
# script drops a saved *preset* and reloads once, and the stylesheet hides the picker, so the top-bar switch is the
# only theme control. Only the preset names are removed: the app's own theme is saved as "Custom Theme" (Streamlit
# 1.50) or "Custom Theme Dark/Light/Auto" (1.68, Community Cloud), and removing that re-saves it on every load,
# which reloaded the page forever (the flicker on the deployed app). The reload also happens at most once per tab.
THEME_GUARD = """<script>
(function () {
  try {
    const PRESETS = ["Light", "Dark", "Use system setting"];
    const store = window.parent.localStorage, tab = window.parent.sessionStorage;
    let stale = false;
    for (let n = store.length - 1; n >= 0; n--) {
      const k = store.key(n);
      if (!k || k.indexOf("stActiveTheme-") !== 0) continue;
      let name = "";
      try { name = JSON.parse(store.getItem(k)).name; } catch (e) { continue; }
      if (PRESETS.indexOf(name) >= 0) { store.removeItem(k); stale = true; }
    }
    if (stale && !tab.getItem("rocketlabThemeReset")) {
      tab.setItem("rocketlabThemeReset", "1");
      window.parent.location.reload();
    }
  } catch (e) {}
})();
</script>"""


# ---------------------------------------------------------------- two-way bridge for the interactive views
# A tiny static custom component (viz/bridge/index.html): it hosts a self-contained page, reloads it only when
# its version changes, passes small data updates in without reloading, and returns explicit events (a completed
# placement, a button) as its value. Playback and dragging stay in the browser and never cause a rerun.
_bridge_component = components.declare_component("rocketlab_bridge",
                                                 path=str(Path(__file__).parent / "viz" / "bridge"))
_game_component = components.declare_component("orbital_frontier",
                                               path=str(Path(__file__).parent / "viz" / "orbital"))


def bridge(page_html, height, key, data=None, version=None):
    """Render a hosted page; return a new event dict from it (once), or None."""
    version = version or _page_version(page_html)
    ev = _bridge_component(html=page_html, height=height, version=version, data=data or {}, key=key,
                           default=None)
    seen = ss.setdefault("_bridge_seen", {})
    if isinstance(ev, dict) and ev.get("id") and ev["id"] != seen.get(key):
        seen[key] = ev["id"]
        return ev
    return None


def queue_inputs(values):
    """Control values to apply at the start of the next run, before any widget exists (Streamlit refuses to
    change a widget's value after it has been drawn in the current run)."""
    ss.setdefault("_pending_inputs", {}).update(values)


def apply_pending_inputs():
    for key, value in ss.pop("_pending_inputs", {}).items():
        ss[key] = value
        if key.startswith(PERSIST):                     # the Free Play memory must agree with the new value
            ss.setdefault("_ctl_vals", {})[key] = value


def control_values(prefix, settings):
    """Current value of each control (session state, else the remembered Free Play value, else its default)."""
    kept = ss.get("_ctl_vals", {})
    return {k: ss.get(prefix + k, kept.get(prefix + k, s.default)) for k, s in settings.items()}


def toggle_theme():
    ss.light = not ss.light
    st.query_params["theme"] = "light" if ss.light else "dark"


# Free Play controls keep their values while the student visits other pages (Streamlit drops the state of widgets
# that are not drawn). Restoring a value through session state is intended here, so the duplication warning is off.
PERSIST = ("fp_", "fe_")
try:
    from streamlit import config as _st_config
    _st_config.set_option("global.disableWidgetStateDuplicationWarning", True)
except Exception:
    pass


def wkey(prefix, name):
    """Widget key for a control panel; Free Play keys are remembered so the settings survive navigation."""
    key = prefix + name
    if prefix in PERSIST:
        ss.setdefault("_ctl_keys", set()).add(key)
    return key


def restore_lab_settings():
    """
    Put back Free Play control values while another page is open, and re-assign them at the start of every run.

    Streamlit sends a session-state value to a widget's display only if it was assigned in the same run that
    draws the widget; a value assigned on an earlier run (on another page) would still be used by Python but
    the slider would show its default. Re-assigning each remembered value that the student has not just changed
    (equal to the remembered one, or missing) keeps the display and the value in step.
    """
    for key, value in ss.get("_ctl_vals", {}).items():
        if key not in ss or ss[key] == value:
            ss[key] = value


def keep_lab_settings():
    """Remember the current value of every Free Play control (run at the end of each script run)."""
    vals = ss.setdefault("_ctl_vals", {})
    for key in ss.get("_ctl_keys", ()):
        if key in ss:
            vals[key] = ss[key]

# st.fragment (Streamlit >= 1.37) lets the "inspect an instant" slider rerun without rebuilding the 3-D scene
fragment = getattr(st, "fragment", lambda f: f)


# =====================================================================
# Cached simulations: the same settings are never integrated twice. Results are shared, not copied
# (cache_resource), so the cached 3-D scene for a result is reused as well. Nothing mutates a result.
# =====================================================================
@st.cache_resource(max_entries=32, show_spinner=False)
def run_basic(cfg: EngineConfig):
    return simulate(cfg)


@st.cache_resource(max_entries=32, show_spinner=False)
def run_full(cfg: FullEngineConfig):
    return simulate_engine(cfg)


@st.cache_data(max_entries=16, show_spinner=False)
def run_sweep_cached(cfg: FullEngineConfig, param: str, values: tuple, transient: bool):
    return sweep.run_sweep(cfg, param, values, transient)


@st.cache_data(show_spinner=False)
def run_investigation(name: str):
    return investigations.INVESTIGATIONS[name]()


@st.cache_data(max_entries=8, show_spinner=False)
def run_solver_study(kind: str, cfg):
    return validation.engine_solver_sensitivity(cfg) if kind == "full" else validation.basic_solver_sensitivity(cfg)


@st.cache_data(show_spinner=False)
def run_conservation_suite():
    """Every validation check on a spread of operating points (each propellant, cooling, cycle, climb, throttle)."""
    from core.investigations import base_cfg
    cases = [(f"{name}, {cool}", base_cfg(propellant=prop, cooling=cool))
             for name, prop in PROPELLANTS.items() for cool in ("regen", "none")]
    cases += [("LOX/CH4, gas-generator cycle", base_cfg(turbopump=Turbopump("gas_generator"))),
              ("LOX/CH4, expander cycle", base_cfg(turbopump=Turbopump("expander", pressure_ratio=1.4))),
              ("LOX/CH4, 10% film cooling", base_cfg(film_fraction=0.10)),
              ("LOX/CH4, climb 0 → 25 km", base_cfg(climb=(0.0, 25000.0))),
              ("LOX/CH4, throttle to 60% mid-burn", base_cfg(throttle_time=1.0, throttle_level=0.6))]
    rows = []
    for label, cfg in cases:
        for c in validation.engine_checks(simulate_engine(cfg)):
            rows.append({"Case": "Full · " + label, "Check": c["check"], "Relative error": float(c["rel_error"]),
                         "Pass": bool(c["passed"])})
    basics = [("Basic · pump-fed LOX/RP-1, sea level", EngineConfig(GASES[RP1_PRODUCTS], NozzleGeometry(0.06, 8.0))),
              ("Basic · pump-fed, 500 W/K wall loss", EngineConfig(GASES[RP1_PRODUCTS], NozzleGeometry(0.06, 8.0),
                                                                  hA_wall=500.0)),
              ("Basic · N2 blowdown in vacuum", EngineConfig(GASES["Nitrogen (cold gas)"], NozzleGeometry(0.008, 20),
                                                              feed_mode="blowdown", chamber_volume=1e-4,
                                                              valve_area=3e-5, valve_close_time=5, t_end=6,
                                                              ambient_pressure=0)),
              ("Basic · climb 0 → 30 km", EngineConfig(GASES[RP1_PRODUCTS], NozzleGeometry(0.06, 8.0),
                                                        climb=(0.0, 30000.0)))]
    for label, cfg in basics:
        for c in validation.run_all(simulate(cfg)):
            rows.append({"Case": label, "Check": c["check"], "Relative error": float(c["rel_error"]),
                         "Pass": bool(c["passed"])})
    return rows


# =====================================================================
# Controls: on the page, grouped in tabs (the sidebar is only for navigation and progress)
# =====================================================================
def _panel(title, locked, collapsed=False):
    """Bordered control panel (or a collapsed expander) that holds the tabs."""
    box = st.expander(title, expanded=False) if collapsed else st.container(border=True, key=card_key())
    if not collapsed:
        box.markdown(f"#### {title}")
    if locked:
        box.caption(":material/lock: Greyed-out controls are fixed by the mission. Everything else is yours to change.")
    return box


def _metric_row(items):
    """Live-preview strip: [(label, value, delta or None, delta_color)]."""
    cols = st.columns(len(items))
    for col, (label, value, delta, color) in zip(cols, items):
        col.metric(label, value, delta, delta_color=color)


def _fmt_table_cell(val, col: str) -> str:
    """Format a table value cleanly while preserving small error precision."""
    if val is None or (isinstance(val, (float, np.floating)) and np.isnan(val)):
        return "—"
    if isinstance(val, (bool, np.bool_)):
        return "Yes" if val else "No"
    if isinstance(val, (int, np.integer)):
        return f"{int(val)}"
    if isinstance(val, (float, np.floating)):
        x = float(val)
        cname = col.lower()
        if "error" in cname:
            return "0.00" if x == 0 else f"{x:.2e}"
        if "tol" in cname:
            return f"{x:.3g}"
        ax = abs(x)
        if ax == 0:
            return "0"
        if ax < 1e-3 or ax >= 1e6:
            return f"{x:.3e}"
        if ax >= 100:
            return f"{x:.1f}"
        if ax >= 10:
            return f"{x:.2f}"
        return f"{x:.5g}"
    return str(val)


def _table_css(dark: bool) -> str:
    """Theme-aware dashboard table CSS compatible with light and dark modes."""
    if dark:
        bg, hdr_bg, border = "#131720", "#1b2230", "#293245"
        row_alt, row_hover = "rgba(255,255,255,0.025)", "rgba(148,163,184,0.09)"
        ink, hdr_ink, line = "#e2e8f0", "#94a3b8", "#1f2737"
        p_bg, p_ink, p_bd = "rgba(16,185,129,0.16)", "#34d399", "rgba(52,211,153,0.34)"
        f_bg, f_ink, f_bd = "rgba(239,68,68,0.16)", "#f87171", "rgba(248,113,113,0.34)"
        shadow = "none"
    else:
        bg, hdr_bg, border = "#ffffff", "#f8fafc", "#e2e8f0"
        row_alt, row_hover = "#fbfdff", "#f1f5f9"
        ink, hdr_ink, line = "#0f172a", "#475569", "#f1f5f9"
        p_bg, p_ink, p_bd = "#ecfdf5", "#047857", "#a7f3d0"
        f_bg, f_ink, f_bd = "#fef2f2", "#b91c1c", "#fecaca"
        shadow = "0 1px 2px rgba(15,23,42,0.04)"
    return (
        f"<style>"
        f".lab-tbl-wrap{{background:{bg};border:1px solid {border};border-radius:10px;"
        f"overflow:hidden;margin:0.25rem 0 0.85rem 0;box-shadow:{shadow};}}"
        f".lab-tbl-scroll{{overflow-x:auto;overflow-y:auto;}}"
        f".lab-tbl{{width:100%;border-collapse:collapse;font-size:0.875rem;line-height:1.45;"
        f"font-variant-numeric:tabular-nums;color:{ink};margin:0;}}"
        f".lab-tbl thead th{{position:sticky;top:0;z-index:1;background:{hdr_bg};color:{hdr_ink};"
        f"border-bottom:1px solid {border};font-size:0.78rem;font-weight:600;letter-spacing:0.025em;"
        f"padding:10px 14px;text-align:left;white-space:nowrap;}}"
        f".lab-tbl thead th.num{{text-align:right;}}"
        f".lab-tbl thead th.status{{text-align:center;}}"
        f".lab-tbl tbody td{{padding:9px 14px;border-bottom:1px solid {line};vertical-align:middle;}}"
        f".lab-tbl tbody tr:last-child td{{border-bottom:none;}}"
        f".lab-tbl tbody tr:nth-child(even){{background:{row_alt};}}"
        f".lab-tbl tbody tr:hover{{background:{row_hover};}}"
        f".lab-tbl td.key{{font-weight:600;max-width:220px;}}"
        f".lab-tbl td.num{{text-align:right;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;"
        f"font-size:0.83rem;white-space:nowrap;}}"
        f".lab-tbl td.status{{text-align:center;white-space:nowrap;}}"
        f".lab-tbl-wrap.compact{{width:fit-content;max-width:100%;}}"
        f".lab-tbl.compact{{width:auto;}}"
        f".lab-tbl.compact tbody td{{padding:4px 16px;white-space:nowrap;font-size:0.95rem;line-height:1.3;}}"
        f".lab-tbl.compact td.num{{font-family:inherit;font-variant-numeric:tabular-nums;font-size:0.95rem;}}"
        f".lab-tbl.compact thead th{{padding:8px 16px;min-width:4.5rem;max-width:8.5rem;white-space:normal;"
        f"vertical-align:bottom;font-size:0.82rem;line-height:1.25;letter-spacing:normal;text-wrap:balance;}}"
        f".lab-tbl.compact th:first-child,.lab-tbl.compact td:first-child{{position:sticky;left:0;"
        f"background:{hdr_bg};box-shadow:inset -1px 0 {border};font-weight:600;}}"
        f".lab-tbl.compact th:first-child{{z-index:2;min-width:8rem;max-width:11rem;}}"
        f".lab-badge{{display:inline-flex;align-items:center;gap:6px;padding:2px 10px;border-radius:999px;"
        f"font-size:0.76rem;font-weight:600;letter-spacing:0.02em;line-height:1.4;}}"
        f".lab-badge.pass{{background:{p_bg};color:{p_ink};border:1px solid {p_bd};}}"
        f".lab-badge.fail{{background:{f_bg};color:{f_ink};border:1px solid {f_bd};}}"
        f".lab-dot{{width:6px;height:6px;border-radius:50%;background:currentColor;display:inline-block;}}"
        f"</style>"
    )


def _column_decimals(col) -> int | None:
    """One number of decimals for a whole numeric column, so its values line up (None: use the cell format)."""
    x = pd.to_numeric(col, errors="coerce").to_numpy(dtype=float)
    x = x[np.isfinite(x) & (x != 0)]
    if not len(x):
        return None
    big = float(np.abs(x).max())
    if big >= 1e6 or big < 1e-3:
        return None
    want = 1 if big >= 100 else 2 if big >= 10 else 3 if big >= 1 else 2 - int(np.floor(np.log10(big)))
    for d in range(want + 1):                   # fewer decimals when the values need fewer (30, 35, 40 ...)
        if np.allclose(np.round(x, d), x, rtol=0, atol=1e-9):
            return d
    return want


def render_table(data, *, status_cols=("Pass", "Status"), status_labels=("Pass", "Fail"),
                 index_label: str | None = None, num_cols=(), max_height: int | None = None, compact=False):
    """Render a light/dark-aware HTML dashboard table with status pills instead of default checkmarks."""
    df = data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
    if df.empty:
        return
    if index_label is not None:
        df.insert(0, index_label, [str(x) for x in df.index])
        df = df.reset_index(drop=True)
    if max_height is None and len(df) > 10:
        max_height = 400
    cols = list(df.columns)
    num_set = set(num_cols)
    for c in cols:
        if c not in status_cols and pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c]):
            num_set.add(c)
    ths = []
    for c in cols:
        cls = "status" if c in status_cols else ("num" if c in num_set else "")
        disp = html.escape(plots._label(str(c)))
        ths.append(f"<th class='{cls}'>{disp}</th>" if cls else f"<th>{disp}</th>")
    col_dec = {c: _column_decimals(df[c]) for c in num_set if c in df} if compact else {}
    rows_html = []
    for _, row in df.iterrows():
        tds = []
        for idx, c in enumerate(cols):
            val = row[c]
            if c in status_cols:
                ok = val in (True, np.bool_(True), "Pass", "PASS", "Met", "Yes")
                scls = "pass" if ok else "fail"
                slabel = html.escape(status_labels[0] if ok else status_labels[1])
                cell = f"<span class='lab-badge {scls}'><span class='lab-dot'></span>{slabel}</span>"
                tds.append(f"<td class='status'>{cell}</td>")
            else:
                d = col_dec.get(c)
                if d is not None and isinstance(val, (int, float, np.integer, np.floating)) and np.isfinite(val):
                    text = "0" if val == 0 else f"{float(val):.{d}f}"
                else:
                    text = html.escape(_fmt_table_cell(val, str(c)))
                ccls = "num" if c in num_set else ("key" if idx == 0 else "")
                tds.append(f"<td class='{ccls}'>{text}</td>" if ccls else f"<td>{text}</td>")
        rows_html.append(f"<tr>{''.join(tds)}</tr>")
    scroll_style = f" style='max-height:{int(max_height)}px;'" if max_height else ""
    body = (
        f"{_table_css(plots.DARK)}"
        f"<div class='lab-tbl-wrap{' compact' if compact else ''}'><div class='lab-tbl-scroll'{scroll_style}>"
        f"<table class='lab-tbl{' compact' if compact else ''}'><thead><tr>{''.join(ths)}</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody></table></div></div>"
    )
    st.html(body)


def basic_controls(prefix: str, locked: dict | None = None, collapsed=False) -> EngineConfig:
    """Parameter panel for the basic chamber + nozzle lab. Locked keys are shown but disabled."""
    locked = locked or {}
    L = lambda k: k in locked
    box = _panel(":material/tune: Chamber & nozzle controls", locked, collapsed)
    t_gas, t_ch, t_noz, t_env = box.tabs([":material/propane_tank: Gas & feed", ":material/local_fire_department: Chamber", ":material/air: Nozzle", ":material/public: Flight & timing"])

    a, b, c3 = t_gas.columns(3)
    gas_names = list(GASES)
    gname = a.selectbox("Working gas", gas_names, key=wkey(prefix, "gas"),
                        index=gas_names.index(locked.get("gas", RP1_PRODUCTS)), disabled=L("gas"))
    gas = GASES[gname]
    feed_mode = a.radio("Feed system", ["pump", "blowdown"], key=wkey(prefix, "feed"),
                        index=["pump", "blowdown"].index(locked.get("feed_mode", "pump")), disabled=L("feed_mode"),
                        format_func=lambda m: "Pump-fed (hot fire)" if m == "pump" else "Blowdown tank (cold gas)")
    cfg = dict(gas=gas, feed_mode=feed_mode)
    if feed_mode == "pump":
        cfg["mdot_feed"] = b.slider("Propellant mass flow ṁ (kg/s)", 0.1, 50.0, 5.0, 0.1, key=wkey(prefix, "mdot"))
        cfg["T_feed"] = b.slider("Flame / inflow temperature (K)", 250.0, 4000.0,
                                 float(locked.get("T_feed", gas.T_typical)), 10.0, key=wkey(prefix, "Tf"),
                                 disabled=L("T_feed"))
    else:
        cfg["tank_p_init"] = b.slider("Tank starting pressure (bar)", 10.0, 400.0, 200.0, 5.0,
                                      key=wkey(prefix, "pt")) * 1e5
        cfg["tank_volume"] = b.slider("Tank volume (L)", 1.0, 200.0, 50.0, 1.0, key=wkey(prefix, "Vt")) / 1000
        cfg["tank_T_init"] = c3.slider("Tank temperature (K)", 200.0, 600.0,
                                       float(locked.get("tank_T_init", 300.0)), 5.0, key=wkey(prefix, "Tt"),
                                       disabled=L("tank_T_init"))
        cfg["valve_area"] = c3.slider("Valve flow area (mm²)", 1.0, 500.0, 30.0, 1.0, key=wkey(prefix, "Av")) * 1e-6
        cfg["T_feed"] = cfg["tank_T_init"]
    cfg["throttle"] = c3.slider("Throttle / valve opening", *asm.slider_args("basic", "thr")[:2],
                                float(locked.get("throttle", 1.0)), asm.slider_args("basic", "thr")[2],
                                key=wkey(prefix, "thr"), disabled=L("throttle"))
    a.caption(f"γ = {gas.gamma:.3f} · molar mass {gas.molar_mass:.1f} kg/kmol")

    a, b = t_ch.columns(2)
    cfg["chamber_volume"] = a.slider("Chamber volume (L)", 0.05, 50.0, 10.0, 0.05, key=wkey(prefix, "Vc")) / 1000
    cfg["hA_wall"] = b.slider("Wall heat loss hA (W/K)", 0.0, 2000.0, 0.0, 10.0, key=wkey(prefix, "hA"),
                              help="0 = adiabatic chamber. Larger values leak heat out through the wall.")

    a, b = t_noz.columns(2)
    dt = a.slider("Throat diameter (mm)", 2.0, 200.0, 60.0 if feed_mode == "pump" else 8.0, 0.5, key=wkey(prefix, "dt"))
    eps = a.slider("Expansion ratio Ae/At", *asm.slider_args("basic", "eps")[:2],
                   float(locked.get("expansion_ratio", 8.0 if feed_mode == "pump" else 20.0)),
                   asm.slider_args("basic", "eps")[2], disabled=L("expansion_ratio"),
                   key=wkey(prefix, "eps"))
    geom = divergence_controls(b, prefix, dt / 1000, eps)
    a.caption(f"Exit diameter = {geom.exit_diameter*1000:.1f} mm")

    pa, climb, t_open, t_close, t_end = environment_controls(t_env, prefix, locked, 2.0)
    cfg = EngineConfig(nozzle=geom, ambient_pressure=pa, climb=climb, valve_open_time=t_open,
                       valve_close_time=t_close, t_end=t_end, **cfg)

    # live preview (pump mode has an analytical steady state; a blowdown never settles)
    if feed_mode == "pump" and cfg.throttle > 0:
        p_ss = steady_chamber_pressure(cfg)
        s = solve_nozzle(p_ss, cfg.T_feed, pa, gas, geom)
        if cfg.hA_wall > 0:
            st.caption(f"**Adiabatic estimate** · steady state for the current settings, *excluding* the wall heat "
                       f"loss (hA = {cfg.hA_wall:.0f} W/K). The full simulation includes it, so its chamber "
                       "pressure, thrust and Isp come out lower than these numbers.")
            tag = " (adiabatic est.)"
        else:
            st.caption("**Live preview** · steady state for the current settings (updates as you move sliders)")
            tag = ""
        _metric_row([("Chamber pressure" + tag, f"{p_ss/1e5:.1f} bar", None, "off"),
                     ("Thrust" + tag, f"{s.thrust/1e3:.2f} kN", None, "off"),
                     ("Isp" + tag, f"{s.isp:.1f} s", None, "off"),
                     ("Nozzle", s.regime.split(" (")[0], None, "off")])
    return cfg


def divergence_controls(c, prefix, throat_diameter, eps, **geom_kw):
    """Conical-nozzle half-angle and divergence loss; returns the NozzleGeometry."""
    half = c.slider("Nozzle cone half-angle α (deg)", *asm.slider_args("full", "half")[:2], 15.0,
                    asm.slider_args("full", "half")[2], key=wkey(prefix, "half"),
                    help="Smaller angles waste less momentum sideways but make a longer, heavier nozzle.")
    loss = c.checkbox("Include divergence loss λ = (1 + cos α)/2", True, key=wkey(prefix, "divl"),
                      help="Untick to see the ideal, perfectly axial exit flow.")
    geom = NozzleGeometry(throat_diameter, eps, half_angle_div_deg=half, divergence_loss=loss, **geom_kw)
    c.caption(f"λ = {geom.divergence_factor:.4f}: {100*(1-geom.divergence_factor):.2f}% of the jet momentum leaves "
              "sideways" if loss and eps > 1 else "λ = 1 (no divergence loss)")
    return geom


def environment_controls(c, prefix, locked, default_burn):
    a, b = c.columns(2)
    climb = None
    if "climb" in locked:
        climb = tuple(locked["climb"])
        pa = atm_pressure(climb[0])
        a.text_input("Ambient", f"climb {climb[0]/1000:.0f} → {climb[1]/1000:.0f} km (locked)", disabled=True,
                     key=wkey(prefix, "pa_l"))
    elif "ambient_pressure" in locked:
        pa = locked["ambient_pressure"]
        a.text_input("Ambient pressure", f"{pa/1e5:.3f} bar (locked)", disabled=True, key=wkey(prefix, "pa_l"))
    else:
        choice = a.selectbox("Where is the engine?", list(AMBIENT_PRESETS) + [CLIMB], key=wkey(prefix, "pa"))
        if choice == CLIMB:
            h0, h1 = a.slider("Altitude at ignition → at shutdown (km)", 0.0, 80.0, (0.0, 25.0), 0.5,
                              key=wkey(prefix, "alt_range"))
            climb = (1000 * h0, 1000 * h1)
            pa = atm_pressure(climb[0])
            a.caption(f"Outside pressure {atm_pressure(climb[0])/1e5:.3f} → {atm_pressure(climb[1])/1e5:.4f} bar. "
                      "Altitude rises steadily while the valves are open (a time-compressed ascent).")
        else:
            pa = AMBIENT_PRESETS[choice]
    if "valve_close_time" in locked:
        t_open, t_close, t_end = locked["valve_open_time"], locked["valve_close_time"], locked["t_end"]
        b.caption(f":material/lock: Burn schedule: valves open {t_open}–{t_close} s, simulated to {t_end} s")
    else:
        burn = b.slider("Burn duration (s)", 0.2, 20.0, default_burn, 0.1, key=wkey(prefix, "tb"))
        t_open, t_close, t_end = 0.05, 0.05 + burn, 0.05 + burn * 1.25 + 0.2
    return pa, climb, t_open, t_close, t_end


def full_controls(prefix: str, locked: dict | None = None, collapsed=False, preview=True) -> FullEngineConfig:
    """Full Engine control panel on the page: one tab per subsystem, three columns of controls per tab."""
    locked = locked or {}
    L = lambda k: k in locked
    box = _panel(":material/tune: Engine controls", locked, collapsed)
    (t_prop, t_valve, t_cham, t_cool, t_turbo, t_env, t_adv) = box.tabs(
        [":material/propane_tank: Propellant & pumps", ":material/valve: Valves", ":material/local_fire_department: Chamber & nozzle",
         ":material/ac_unit: Cooling", ":material/settings: Turbopump", ":material/public: Flight & timing", ":material/build: Advanced"])

    # ---- propellant & pumps
    a, b, c3 = t_prop.columns(3)
    names = list(PROPELLANTS)
    pname = a.selectbox("Propellant combination", names, key=wkey(prefix, "prop"),
                        index=names.index(locked.get("propellant", "LOX / Methane")), disabled=L("propellant"))
    prop = PROPELLANTS[pname]
    eta_p = a.slider("Pump efficiency", 0.3, 0.9, 0.65, 0.05, key=wkey(prefix, "etap"))
    p_f = b.slider("Fuel pump pressure (bar)", 10.0, 250.0, float(locked.get("p_fuel_supply", 70e5)) / 1e5,
                   1.0, key=wkey(prefix, "pf"), disabled=L("p_fuel_supply")) * 1e5
    p_o = b.slider("LOX pump pressure (bar)", 10.0, 250.0, float(locked.get("p_ox_supply", 60e5)) / 1e5,
                   1.0, key=wkey(prefix, "po"), disabled=L("p_ox_supply")) * 1e5
    mft = c3.slider("Fuel loaded (kg)", 1.0, 200.0, 20.0, 1.0, key=wkey(prefix, "mft"))
    mot = c3.slider("LOX loaded (kg)", 1.0, 400.0, 50.0, 1.0, key=wkey(prefix, "mot"))

    # ---- valves (+ mid-burn event; its timing is resolved after the burn schedule is known)
    a, b, c3 = t_valve.columns(3)
    lo, hi, step = asm.slider_args("full", "fv")         # limits shared with the workbench parts and player inputs
    fv = a.slider("Fuel mixing valve (%)", lo, hi, int(round(100 * locked.get("fuel_valve", 1.0))), step,
                  key=wkey(prefix, "fv"), disabled=L("fuel_valve")) / 100
    ov = b.slider("LOX mixing valve (%)", lo, hi, int(round(100 * locked.get("ox_valve", 1.0))), step,
                  key=wkey(prefix, "ov"), disabled=L("ox_valve")) / 100
    thr_on = c3.checkbox("Throttle both valves mid-burn", key=wkey(prefix, "thr_on"), disabled=L("throttle_time"),
                         help="Operate the engine during the run: at the chosen moment both valves close part-way, "
                              "and the chamber goes through a second transient.")
    frac, lvl = 0.5, 1.0
    if thr_on:
        frac = c3.slider("When (% of the burn)", 20, 80, 50, 5, key=wkey(prefix, "thr_t")) / 100
        lvl = c3.slider("New opening (% of set opening)", 20, 95, 60, 5, key=wkey(prefix, "thr_l")) / 100
    a.caption("Valves set the mixture ratio O/F and the total flow (throttle).")

    # ---- chamber & nozzle
    a, b, c3 = t_cham.columns(3)
    dt = a.slider("Throat diameter (mm)", 20.0, 150.0, float(locked.get("throat_diameter", 0.062)) * 1000, 1.0,
                  key=wkey(prefix, "dt"))
    lstar = a.slider("Chamber length L* = V/At (m)", 0.4, 3.0, 1.1, 0.05, key=wkey(prefix, "ls"),
                     help="Longer = more time for the propellant to burn, slower start-up, more wall to cool.")
    cr = b.slider("Contraction ratio Ac/At", 2.0, 8.0, 4.0, 0.5, key=wkey(prefix, "cr"))
    eps = b.slider("Expansion ratio Ae/At", *asm.slider_args("full", "eps")[:2],
                   float(locked.get("expansion_ratio", 6.0)), asm.slider_args("full", "eps")[2],
                   key=wkey(prefix, "eps"), disabled=L("expansion_ratio"))
    geom = divergence_controls(c3, prefix, dt / 1000, eps, contraction_ratio=cr)

    # ---- cooling
    a, b, c3 = t_cool.columns(3)
    modes = ["regen", "none"]
    cooling = a.radio("Cooling", modes, key=wkey(prefix, "cool"), index=modes.index(locked.get("cooling", "regen")),
                      disabled=L("cooling"),
                      format_func=lambda m: "Regenerative (fuel in wall channels)" if m == "regen" else "None (bare wall)")
    mats = list(WALL_MATERIALS)
    mat = a.selectbox("Wall material", mats, key=wkey(prefix, "mat"), index=mats.index(locked.get("material", mats[0])),
                      disabled=L("material"))
    a.caption(f"k = {WALL_MATERIALS[mat][0]:.0f} W/m·K, limit {WALL_MATERIALS[mat][1]:.0f} K")
    off = cooling == "none"
    tw = b.slider("Wall thickness (mm)", 0.3, 5.0, 1.0, 0.1, key=wkey(prefix, "tw"), disabled=off)
    lim = partial(asm.slider_args, "full")
    nch = b.slider("Number of channels", *lim("nch")[:2], 100, lim("nch")[2], key=wkey(prefix, "nch"), disabled=off)
    wch = c3.slider("Channel width (mm)", *lim("wch")[:2], 1.2, lim("wch")[2], key=wkey(prefix, "wch"), disabled=off)
    hch = c3.slider("Channel height (mm)", *lim("hch")[:2], 2.5, lim("hch")[2], key=wkey(prefix, "hch"), disabled=off)
    jacket = CoolingJacket(nch, wch / 1000, hch / 1000, tw / 1000, mat)
    film = b.slider("Film cooling: % of fuel sprayed on the wall", *lim("film")[:2], 0, lim("film")[2],
                    key=wkey(prefix, "film"),
                    help="Film fuel shields the wall but does not burn, so it costs some Isp.") / 100

    # ---- turbopump
    a, b, c3 = t_turbo.columns(3)
    cycles = list(CYCLES)
    cycle = a.selectbox("What drives the pumps?", cycles, key=wkey(prefix, "cyc"), format_func=CYCLES.get,
                        index=cycles.index(locked.get("cycle", "none")), disabled=L("cycle"),
                        help="None: the pump pressures are simply imposed. Gas generator: burn a little extra "
                             "propellant to spin the turbine, then dump it. Expander: fuel heated in the cooling "
                             "jacket spins the turbine on its way to the injector.")
    eta_t, pr, t_in, eta_m = 0.6, 20.0, 900.0, 0.95
    if cycle != "none":
        eta_t = b.slider("Turbine efficiency", *lim("etat")[:2], 0.6, lim("etat")[2], key=wkey(prefix, "etat"))
        eta_m = b.slider("Mechanical efficiency (bearings, gears)", *lim("etam")[:2], 0.95, lim("etam")[2],
                         key=wkey(prefix, "etam"),
                         help="Share of the turbine's power that reaches the pumps: η_m·W_turbine = W_pumps.")
        if cycle == "gas_generator":
            pr = c3.slider("Turbine pressure ratio", *lim("prgg")[:2], 20.0, lim("prgg")[2], key=wkey(prefix, "prgg"))
            t_in = c3.slider("Turbine inlet temperature (K)", *lim("tin")[:2], 900.0, lim("tin")[2],
                             key=wkey(prefix, "tin"),
                             help="Set by the gas-generator mixture; limited by uncooled turbine blades.")
        else:
            pr = c3.slider("Turbine pressure ratio", *lim("prex")[:2], 1.4, lim("prex")[2], key=wkey(prefix, "prex"),
                           help="The turbine sits in the fuel line: the fuel pump must supply this ratio times the "
                                "injector inlet pressure.")
    else:
        b.caption("Pick a cycle to see whether a real turbine could drive these pumps.")
    tp = Turbopump(cycle, eta_t, pr, t_in, eta_m)

    # ---- advanced
    a, b, c3 = t_adv.columns(3)
    lim = partial(asm.slider_args, "full")
    inj_f = a.slider("Injector fuel orifices Cd·A (mm²)", *lim("injf")[:2], 55.0, lim("injf")[2],
                     key=wkey(prefix, "injf")) * 1e-6
    inj_o = a.slider("Injector LOX orifices Cd·A (mm²)", *lim("injo")[:2], 90.0, lim("injo")[2],
                     key=wkey(prefix, "injo")) * 1e-6
    vf = b.slider("Fuel valve Cd·A fully open (mm²)", 5.0, 400.0, 60.0, 1.0, key=wkey(prefix, "vf")) * 1e-6
    vo = b.slider("LOX valve Cd·A fully open (mm²)", 5.0, 400.0, 120.0, 1.0, key=wkey(prefix, "vo")) * 1e-6
    ramp = c3.slider("Valve stroke time (ms)", 5, 300, 50, 5, key=wkey(prefix, "ramp")) / 1000

    # ---- flight & timing
    pa, climb, t_open, t_close, t_end = environment_controls(t_env, prefix, locked, 2.0)
    ramp = min(ramp, 0.45 * (t_close - t_open))
    t_thr = None
    if thr_on:
        t_thr = t_open + frac * (t_close - t_open)
        ramp = min(ramp, 0.45 * (t_close - t_thr), 0.45 * (t_thr - t_open))
        c3_note = t_valve.columns(3)[2]
        c3_note.caption(f"Valves move to {100*lvl:.0f}% at t = {t_thr:.2f} s")

    cfg = FullEngineConfig(propellant=prop, nozzle=geom, chamber_volume=lstar * geom.At, ambient_pressure=pa,
                           p_fuel_supply=p_f, p_ox_supply=p_o, pump_efficiency=eta_p, fuel_valve=fv, ox_valve=ov,
                           valve_cda_fuel=vf, valve_cda_ox=vo, inj_cda_fuel=inj_f, inj_cda_ox=inj_o,
                           cooling=cooling, jacket=jacket, film_fraction=film, turbopump=tp,
                           m_fuel_tank0=mft, m_ox_tank0=mot, climb=climb, throttle_time=t_thr, throttle_level=lvl,
                           valve_open_time=t_open, valve_close_time=t_close, valve_ramp=ramp, t_end=t_end)
    if preview:
        live_preview(cfg)
    return cfg


def live_preview(cfg):
    """Where the engine will settle, from the algebraic flow balance (instant: no ODE)."""
    op = steady_operating_point(cfg)
    st.caption("**Live preview** · where the engine will settle with these settings (updates as you move sliders; "
               "press the button for the full start-up → burn → shutdown simulation)")
    if op is None:
        st.warning("With these settings the engine cannot run: no propellant reaches the chamber.")
        return
    js, ns = op["jacket"], op["nozzle"]
    wall_ok = js.T_wg.max() <= cfg.jacket.T_wall_limit
    fuel_ok = js.T_out <= cfg.propellant.fuel.T_limit or cfg.cooling != "regen"
    items = [("Thrust", f"{ns.thrust/1e3:.1f} kN", None, "off"),
             ("Isp", f"{ns.isp:.0f} s", None, "off"),
             ("Chamber", f"{op['p_c']/1e5:.0f} bar", None, "off"),
             ("Mixture O/F", f"{op['of']:.2f}", None, "off"),
             ("Hottest wall", f"{js.T_wg.max():.0f} K",
              ("OK" if wall_ok else "TOO HOT") + f" (limit {cfg.jacket.T_wall_limit:.0f} K)",
              "normal" if wall_ok else "inverse"),
             ("Fuel out of jacket", f"{js.T_out:.0f} K",
              ("OK" if fuel_ok else "TOO HOT") + f" (limit {cfg.propellant.fuel.T_limit:.0f} K)",
              "normal" if fuel_ok else "inverse")]
    if cfg.turbopump.active:
        if np.isfinite(op["mdot_gg"]):
            margin = delivered_power(cfg, op["turbine_power"]) - op["pump_power"]
            items.append(("Turbine − pumps", f"{margin/1e3:+.0f} kW",
                          "cycle closes" if margin >= -1.0 else "not enough power",
                          "normal" if margin >= -1.0 else "inverse"))
        else:
            items.append(("Turbine − pumps", "—", "GG can't close", "inverse"))
    _metric_row(items)


# =====================================================================
# Result displays
# =====================================================================
# Per-session caches of built views. A 3-D entry is ~3 MB of figure plus ~3.4 MB of page, so they are bounded
# (most recently used kept) and hold only the current theme's page: unbounded, one student visiting every lab
# and chapter in both themes kept ~110 MB, enough for a few students to exhaust a small hosted server.
SCENE_CACHE_SIZE, REPLAY_CACHE_SIZE = 3, 6


def _cache_entry(name, key):
    """(cache, entry or None) for a bounded session cache; a hit becomes the most recently used entry."""
    cache = ss.setdefault(name, {})
    entry = cache.pop(key, None)
    if entry is not None:
        cache[key] = entry
    return cache, entry


def _cache_store(cache, key, entry, limit):
    cache[key] = entry
    while len(cache) > limit:
        cache.pop(next(iter(cache)))                    # dicts keep insertion order: the first is the oldest


def _page_version(page):
    return hashlib.md5(page.encode(), usedforsecurity=False).hexdigest()   # a change marker, not security


def scene(res, key, ctx=None):
    """
    3-D animated view with its telemetry panel, playback controls and the inputs a student can edit.

    Shared by Free Play and Mission Mode. `ctx`: prefix (widget-key prefix of the page's controls), locked
    (mission locks) and targets (mission targets for the gauges). The figure and its page are cached per result,
    theme and targets, so widget interaction does not rebuild them; the inputs travel as data, so changing a
    control does not reload the player either.
    """
    ctx = ctx or {}
    lab = "full" if getattr(res, "kind", "") == "full" else "basic"
    targets = ctx.get("targets")
    light = bool(ss.get("light"))
    cache, entry = _cache_entry("_scene_cache", key)
    if not isinstance(entry, dict) or entry.get("res") is not res or entry.get("targets") != targets:
        fig = scene3d.build_scene(res, targets=targets)
        entry = {"res": res, "fig": fig, "height": int(fig.layout.height), "html": {}, "targets": targets}
        _cache_store(cache, key, entry, SCENE_CACHE_SIZE)
    if light not in entry["html"]:                     # only the current theme's page is kept
        page = scene3d.player_html(entry["fig"], light=light)
        entry["html"] = {light: (page, _page_version(page))}
    page, version = entry["html"][light]
    prefix = ctx.get("prefix")
    inputs = (asm.player_inputs(lab, control_values(prefix, asm.lab_settings(lab)), ctx.get("locked"))
              if prefix else [])
    ev = bridge(page, entry["height"] + 260, key=key + "_player", data={"inputs": inputs}, version=version)
    if ev and ev.get("type") == "set_inputs" and prefix:
        ok, bad = asm.validate_inputs(lab, ev.get("values"), ctx.get("locked"))
        for k_, why in bad:
            st.warning(why, icon=":material/lock:")
        if ok:
            queue_inputs({prefix + k_: v for k_, v in ok.items()})
            names = ", ".join(f"{asm.lab_settings(lab)[k_].label} = {asm.lab_settings(lab)[k_].show(v)}"
                              for k_, v in ok.items())
            st.toast(f"Set {names}. The controls show it now; run again to see its effect.", icon=":material/tune:")
            st.rerun()
    st.caption("Play / Pause / Restart, step frame by frame, or jump to ignition, a throttle change or shutdown: "
               "the model, the clock and every gauge follow the same frame. Click a gauge for its history; click the "
               "nozzle or a valve (or a chip under the controls) to change that input for the next run. Drag to "
               "rotate, scroll to zoom. Chamber and nozzle are to scale; tanks, pumps, valves and pipes are symbolic.")


def launch_replay(res, key, ctx=None, flight=None):
    """Launch Replay of a run (prescribed ascent or test stand) or of a flight-model result, on one clock."""
    ctx = ctx or {}
    light = bool(ss.get("light"))
    status = ctx.get("status")
    src = flight if flight is not None else res
    cache, entry = _cache_entry("_replay_cache", key)
    if not isinstance(entry, dict) or entry.get("src") is not src or entry.get("status") != status:
        data = replay.replay_from_flight(src, status) if flight is not None else replay.replay_from_run(src, status)
        entry = {"src": src, "status": status, "data": data, "html": {}}
        _cache_store(cache, key, entry, REPLAY_CACHE_SIZE)
    if light not in entry["html"]:
        page = replay.replay_html(entry["data"], light)
        entry["html"] = {light: (page, _page_version(page))}
    page, version = entry["html"][light]
    bridge(page, 760, key=key + "_replay", version=version)


def downloads(res, key):
    """CSV downloads of a run: full time history and the summary numbers."""
    with st.expander("Download this run's data (CSV)"):
        a, b = st.columns(2)
        a.download_button("Time history (every output step)", export.to_csv(export.history_frame(res)),
                          file_name=f"{key}_time_history.csv", mime="text/csv", key=key + "_dl_hist")
        b.download_button("Summary (settings + design point)", export.to_csv(export.summary_frame(res)),
                          file_name=f"{key}_summary.csv", mime="text/csv", key=key + "_dl_sum")
        st.caption("Opens in Excel, MATLAB, or pandas (pd.read_csv). Columns carry their units.")


def climb_section(res, key, speed=1.0):
    if not getattr(res.config, "climb", None):
        return
    st.markdown("#### Climb through the atmosphere")
    st.plotly_chart(plots.add_playback(plots.climb_history(res), speed=speed), theme=None, key=key + "_climb")
    st.caption("A fixed nozzle is only ideally expanded at one altitude (where pe = pa). Below it the nozzle is "
               "over-expanded and the exit flow is squeezed by oblique shocks; if pe falls under ~0.4·pa the flow "
               "would separate from the wall. Above it the nozzle is under-expanded and Isp keeps rising as pa drops.")


def validation_table(checks):
    render_table([{"Check": c["check"], "Relative error": f"{c['rel_error']:.2e}",
                   "Status": bool(c["passed"])} for c in checks], num_cols=("Relative error",))


def steady_section(res, key):
    """Part F: steady-flow (SSSF) prediction side by side with the transient simulation."""
    st.markdown("#### Steady-flow prediction vs transient simulation")
    sp, rows = performance.steady_vs_transient(res)
    if sp is None:
        if getattr(res, "kind", "") != "full" and res.config.feed_mode == "blowdown":
            st.info("A blowdown system has no steady operating point: the tank pressure falls throughout the burn, "
                    "so the chamber never settles. Each instant is still quasi-steady in the nozzle.")
        else:
            st.info("Steady-flow analysis finds no operating point for these settings (no flow).")
        return
    speed = playback_speed(key + "_svt")
    st.plotly_chart(plots.add_playback(plots.steady_vs_transient(res, sp), speed=speed), theme=None,
                    key=key + "_svt")
    fmt = lambda v: "—" if v is None else f"{v:.3g}" if abs(v) < 1 else f"{v:,.2f}"
    render_table([{k: (fmt(v) if not isinstance(v, str) else v) for k, v in r.items()} for r in rows])
    t_s = performance.settling_time(res, sp["p_c"])
    st.caption(f"Steady prediction: {sp['note']}. The transient run adds what steady analysis cannot see: the chamber "
               "is a storage volume that must fill before it reaches the steady point, and it empties after shutdown. "
               + (f"Chamber pressure settles within 1% of the steady value {1000*t_s:.1f} ms after the valves open."
                  if t_s is not None else "Within this burn the chamber pressure never comes within 1% of the steady value."))


def basic_energy_section(res, key):
    """Part F energy-balance display for the Basic Lab (chamber first law over the whole run)."""
    st.markdown("#### Energy balance over the run")
    eb = performance.energy_balance(res)
    a, b = st.columns([3, 2])
    a.plotly_chart(plots.basic_energy_bars(eb), theme=None, key=key + "_eb")
    b.markdown("**Chamber first law** (transient control volume)")
    b.latex(r"\Delta U_{c} = \int \dot m_{in} h_{in}\,dt - \int \dot m_{out} h_c\,dt + \int \dot Q\,dt")
    eff = 100 * eb["Jet kinetic energy (work output)"] / eb["Enthalpy into nozzle"] if eb["Enthalpy into nozzle"] > 0 else 0
    b.markdown(f"- Nozzle conversion efficiency (jet KE ÷ enthalpy in): **{eff:.1f}%**\n"
               f"- Balance residual: {eb['residual']:.2e} kJ (relative {eb['relative residual']:.1e})")
    b.caption("The nozzle is adiabatic, so the enthalpy it receives leaves either as jet kinetic energy (useful work) "
              "or as enthalpy still in the hot exhaust.")


def altitude_note(res, k):
    return (f" · altitude {res.altitude[k]/1000:.1f} km, pa = {res.pa[k]/1e5:.4f} bar"
            if getattr(res.config, "climb", None) else "")


def warnings_box(res):
    """Operating-limit warnings, grouped so they don't bury the results."""
    if res.warnings:
        with st.container(border=True, key=card_key()):
            st.markdown(f":material/warning: **{len(res.warnings)} warning{'s' if len(res.warnings) > 1 else ''} from this run**")
            for w in res.warnings:
                st.warning(w)


def playback_speed(key, sweep=False):
    """
    Playback speed for the charts of one page section (its own setting, remembered across pages).

    Time charts: 1× = real time. Sweeps: 1× = one operating point every plots.SWEEP_POINT_MS ms.
    """
    k = "spd_" + key
    ss.setdefault("_ctl_keys", set()).add(k)           # survive navigation like the lab controls
    default = 1.0 if sweep else 0.25
    helptext = (f"How fast ▶ Play steps through the sweep: 1× = one operating point every "
                f"{plots.SWEEP_POINT_MS} ms." if sweep else
                "How fast ▶ Play runs through the burn: 1× = real time, 0.1× = ten times slower (good for the "
                "start-up, which takes only tens of milliseconds).")
    return st.radio(":material/speed: Playback speed", plots.PLAY_SPEEDS, index=plots.PLAY_SPEEDS.index(default),
                    key=k, horizontal=True, format_func=lambda v: f"{v:g}×", help=helptext)


def history_tabs(tabs, key):
    """Single-topic time charts, one per tab, each with a 'what to look for' line and ▶ Play under the chart."""
    labels = [t[0] for t in tabs]
    speed = playback_speed(key + "_hist")
    for (label, fig, look), tab in zip(tabs, st.tabs(labels)):
        with tab:
            st.caption(":material/visibility: **What to look for:** " + look)
            plots.add_playback(fig, speed=speed)
            st.plotly_chart(fig, theme=None, key=f"{key}_h_{label}")
    return speed


def show_basic(res, key="basic", ctx=None):
    cfg = res.config
    k_peak = int(np.argmax(res.thrust))
    m = st.columns(5)
    m[0].metric("Peak thrust", f"{res.thrust.max()/1e3:.2f} kN")
    m[1].metric("Isp at peak", f"{res.isp[k_peak]:.1f} s")
    m[2].metric("Peak chamber pressure", f"{res.p_c.max()/1e5:.1f} bar")
    m[3].metric("Total impulse", f"{res.total_impulse:,.0f} N·s")
    m[4].metric("Propellant used", f"{res.M_in[-1]:.2f} kg")
    warnings_box(res)

    t_view, t_replay, t_hist, t_inst, t_energy, t_steady, t_data = st.tabs(
        [":material/view_in_ar: 3-D view", ":material/flight_takeoff: Launch replay", ":material/show_chart: Over time",
         ":material/search: Inspect an instant", ":material/bolt: Energy", ":material/balance: Steady vs transient",
         ":material/table_view: Data & checks"])
    with t_view:
        scene(res, key, ctx)
    with t_replay:
        launch_replay(res, key, ctx)
    with t_hist:
        climb_section(res, key, history_tabs(plots.basic_tabs(res), key))

    with t_inst:
        @fragment
        def inspect():
            plots.set_theme(not ss.light)
            k = st.slider("Pick a moment in the run", 0, res.t.size - 1, k_peak, key=key + "_k", format="step %d")
            st.caption(f"t = {res.t[k]:.3f} s · {res.regime[k]}" + altitude_note(res, k))
            st.plotly_chart(diagram.basic_schematic(res, k), theme=None, key=key + "_sch")
            prof = nozzle_profile(res.p_c[k], res.T_c[k], res.pa[k], cfg.gas, cfg.nozzle, n=150)
            st.plotly_chart(plots.nozzle_distributions(prof), theme=None, key=key + "_dist")
        inspect()
    with t_energy:
        basic_energy_section(res, key)
    with t_steady:
        steady_section(res, key)
    with t_data:
        st.markdown("**Conservation & consistency checks**")
        validation_table(validation.run_all(res))
        downloads(res, key)


def show_full(res, key="full", ctx=None):
    cfg = res.config
    k0 = res.steady_index()
    s = res.summary()
    gg = cfg.turbopump.cycle == "gas_generator"
    wall_ok = s["Max wall T [K]"] <= cfg.jacket.T_wall_limit
    m = st.columns(6)
    m[0].metric("Thrust", f"{s['Thrust [kN]']:.2f} kN")
    m[1].metric("Isp", f"{s['Isp [s]']:.1f} s", f"system {s['System Isp [s]']:.1f} s (incl. GG)" if gg else None,
                delta_color="off")
    m[2].metric("Chamber", f"{s['p_c [bar]']:.1f} bar", f"{s['T_c [K]']:.0f} K", delta_color="off")
    m[3].metric("Mixture O/F", f"{s['O/F']:.2f}")
    m[4].metric("Hottest wall", f"{s['Max wall T [K]']:.0f} K",
                ("OK" if wall_ok else "TOO HOT") + f" (limit {cfg.jacket.T_wall_limit:.0f} K)",
                delta_color="normal" if wall_ok else "inverse")
    m[5].metric("Fuel at injector", f"{s['Fuel at injector [K]']:.0f} K",
                f"+{s['Fuel at injector [K]'] - cfg.propellant.fuel.T_tank:.0f} K from cooling", delta_color="off")
    warnings_box(res)

    tab_names = [":material/view_in_ar: 3-D view", ":material/flight_takeoff: Launch replay",
                 ":material/show_chart: Over time", ":material/search: Inspect an instant",
                 ":material/bolt: Energy & power", ":material/balance: Steady vs transient",
                 ":material/science: Mixture map", ":material/table_view: Data & checks"]
    t_view, t_replay, t_hist, t_inst, t_energy, t_steady, t_mix, t_data = st.tabs(tab_names)
    with t_view:
        scene(res, key, ctx)
    with t_replay:
        launch_replay(res, key, ctx)
    with t_hist:
        climb_section(res, key, history_tabs(plots.engine_tabs(res), key))

    with t_inst:
        @fragment
        def inspect():
            plots.set_theme(not ss.light)
            k = st.slider("Pick a moment in the run", 0, res.t.size - 1, k0, key=key + "_k", format="step %d")
            st.caption(f"t = {res.t[k]:.3f} s · {res.regime[k]}" + altitude_note(res, k))
            st.plotly_chart(diagram.full_schematic(res, k), theme=None, key=key + "_sch")
            a, b = st.columns([3, 2])
            a.markdown("**Through the wall:** hot gas → wall → fuel")
            a.plotly_chart(plots.jacket_profiles(res.jackets[k], cfg.jacket, cfg.propellant.fuel, cfg.cooling == "regen"),
                           theme=None, key=key + "_jac")
            b.markdown("**Where the power goes**")
            b.plotly_chart(plots.energy_bars(res, k), theme=None, key=key + "_en")
            b.caption("The heat the wall takes from the gas returns to the chamber in the fuel, so regenerative "
                      "cooling costs pump power (pressure drop), not energy.")
            prof = nozzle_profile(res.p_c[k], res.T_c[k], res.pa[k], res.gases[k], cfg.nozzle, n=150)
            st.plotly_chart(plots.nozzle_distributions(prof), theme=None, key=key + "_dist")
        inspect()

    with t_energy:
        power_section(res, key)
        full_energy_section(res, key)
    with t_steady:
        steady_section(res, key)
    with t_mix:
        fig, _, _ = plots.of_sweep(cfg.propellant, res.p_c[k0], res.pa[k0], cfg.nozzle, res.of_in[k0])
        st.plotly_chart(fig, theme=None, key=key + "_of")
        st.caption(f"Isp this engine would give at each mixture ratio, at the same chamber pressure "
                   f"({res.p_c[k0]/1e5:.1f} bar) and nozzle. The dashed line is where you are."
                   + (" Film-cooling fuel is not included: it does not burn." if cfg.film_fraction > 0 else ""))
    with t_data:
        fuel = cfg.propellant.fuel
        rows = [
            ("Fuel pump", "SSSF", f"{res.mdot_f[k0]:.2f} kg/s, 3 → {cfg.p_fuel_supply/1e5:.0f} bar"),
            ("LOX pump", "SSSF", f"{res.mdot_ox[k0]:.2f} kg/s, 3 → {cfg.p_ox_supply/1e5:.0f} bar"),
            ("Both pumps", "SSSF", f"shaft power {res.pump_power[k0]/1e3:.1f} kW"),
            ("Turbine", "SSSF", f"{CYCLES[cfg.turbopump.cycle]}: {res.turbine_power[k0]/1e3:.1f} kW, "
                                f"PR {cfg.turbopump.pressure_ratio:.2f}"
                                + (f", GG flow {res.mdot_gg[k0]:.3f} kg/s" if gg else "")),
            ("Cooling jacket", "SSSF heat exchanger",
             f"Q = {res.Q_regen[k0]/1e3:.0f} kW, fuel {fuel.T_tank:.0f} → {res.T_fuel_inj[k0]:.0f} K, "
             f"Δp = {res.dp_jacket[k0]/1e5:.1f} bar, v = {res.jackets[k0].velocity:.1f} m/s"),
            ("Injector", "SSSF", f"Δp fuel {res.dp_inj_fuel[k0]/1e5:.1f} bar, LOX {res.dp_inj_ox[k0]/1e5:.1f} bar"
                                 + (f", {100*cfg.film_fraction:.0f}% of fuel as wall film" if cfg.film_fraction else "")),
            ("Chamber", "Transient CV", f"{res.p_c[k0]/1e5:.1f} bar, {res.T_c[k0]:.0f} K, L* = {cfg.L_star:.2f} m"),
            ("Nozzle", "SSSF", f"{res.regime[k0]}, Me = {res.Me[k0]:.2f}, pe = {res.pe[k0]/1e5:.3f} bar"),
            ("Tanks", "Transient CV", f"fuel {res.m_ft[-1]:.1f} kg left, LOX {res.m_ot[-1]:.1f} kg left"),
        ]
        if not cfg.turbopump.active:
            rows = [r for r in rows if r[0] != "Turbine"]
        st.markdown("**Every component at the steady part of the burn**")
        render_table(pd.DataFrame(rows, columns=["Component", "Type", "Operating condition"]))
        st.markdown("**Conservation & consistency checks**")
        validation_table(validation.engine_checks(res))
        downloads(res, key)


def full_energy_section(res, key):
    """Part F energy balance for the whole Full Engine run (chamber first law + where the energy went)."""
    st.markdown("#### Energy balance over the run")
    eb = performance.engine_energy_balance(res)
    a, b = st.columns([3, 2])
    a.plotly_chart(plots.engine_energy_bars(eb), theme=None, key=key + "_eb")
    b.markdown("**Chamber first law** (transient control volume)")
    b.latex(r"\Delta U_{c} = \int \dot H_{in}\,dt - \int \dot m_{out} h_c\,dt")
    eff = 100 * eb["Jet kinetic energy (work output)"] / eb["Enthalpy into nozzle"] if eb["Enthalpy into nozzle"] > 0 else 0
    lines = [f"- Nozzle conversion efficiency (jet KE ÷ enthalpy in): **{eff:.1f}%**",
             f"- Pump work: **{eb['Pump work']:.3f} MJ** "
             f"({100*eb['Pump work']/max(eb['Jet kinetic energy (work output)'], 1e-12):.2f}% of the jet energy)",
             f"- Regenerative heat recycled wall → fuel: {eb['Heat recycled wall → fuel']:.2f} MJ",
             f"- ΔU of the chamber over the run: {eb['Change in chamber energy ΔU']:.2e} MJ (it ends nearly empty)",
             f"- Balance residual: {eb['residual']:.2e} MJ (relative {eb['relative residual']:.1e})"]
    if "Turbine work" in eb:
        lines.insert(2, f"- Turbine work: {eb['Turbine work']:.3f} MJ")
    b.markdown("\n".join(lines))
    b.caption("Ḣ_in includes the heat the fuel picked up in the jacket, which equals the heat the wall took from the "
              "gas, so cooling recycles energy instead of losing it. The nozzle is adiabatic: what it receives leaves "
              "as jet kinetic energy (useful work) or as enthalpy still in the hot exhaust.")


def power_section(res, key):
    cfg = res.config
    if not cfg.turbopump.active:
        return
    k = res.steady_index()
    st.markdown("#### Turbopump power balance")
    speed = playback_speed(key + "_pwr")
    a, b = st.columns([3, 2])
    a.plotly_chart(plots.add_playback(plots.power_balance_history(res), speed=speed), theme=None, key=key + "_pwr")
    b.latex(r"\dot W_{turbine} = \eta_t\,\dot m_t\,c_p T_{in}\left[1-PR^{-(\gamma-1)/\gamma}\right]")
    b.latex(r"\eta_m \dot W_{turbine} = \dot W_{pumps} = \sum \dot m\,\Delta p / (\rho\,\eta_p)")
    if cfg.turbopump.cycle == "gas_generator":
        d = DRIVE_GASES[cfg.propellant.name]
        if np.isfinite(res.mdot_gg[k]):
            frac = 100 * res.mdot_gg[k] / max(res.mdot_gg[k] + res.mdot_in[k], 1e-12)
            b.markdown(f"- Gas generator burns **{res.mdot_gg[k]:.3f} kg/s** ({frac:.1f}% of all propellant) at "
                       f"O/F {d['gg_of']:.2f}, {cfg.turbopump.T_inlet:.0f} K\n"
                       f"- Engine Isp **{res.isp[k]:.1f} s** → system Isp **{res.isp_system[k]:.1f} s** once the dumped "
                       "turbine exhaust is counted")
        else:
            b.markdown("- Gas generator **cannot close the power balance** at this operating point "
                       "(infinite GG flow required; system Isp drops to **0.0 s**).")
        b.caption("Open cycle: the turbine gas does no useful work after the turbine, so every kg of it lowers the "
                  "whole engine's Isp. Higher turbine pressure ratio or inlet temperature → less GG flow.")
    else:
        margin = delivered_power(cfg, res.turbine_power[k]) - res.pump_power[k]
        b.markdown(f"- Fuel enters the turbine at **{res.T_fuel_inj[k]:.0f} K** (heated in the jacket)\n"
                   f"- Turbine **{res.turbine_power[k]/1e3:.1f} kW** × η_m {cfg.turbopump.mechanical_efficiency:.2f} "
                   f"= {delivered_power(cfg, res.turbine_power[k])/1e3:.1f} kW to the shaft, pumps need "
                   f"**{res.pump_power[k]/1e3:.1f} kW**: "
                   + ("**cycle closes** (margin >= 0)" if margin >= 0 else "**cycle does not close**"))
        b.caption("Closed cycle: no propellant is dumped, but the turbine can only use the heat the jacket picks up, "
                  "which limits how high the chamber pressure can go.")


def save_button(col, res, key, default_label=None):
    n = len(ss.saved_runs) + 1
    label = col.text_input("Label", default_label or f"Run {n}", label_visibility="collapsed", key=f"{key}_lbl{n}")
    if col.button("Save for comparison", icon=":material/bookmark_add:", key=key + "_save"):
        ss.saved_runs.append((label, res))
        st.toast(f"Saved '{label}'")


# =====================================================================
# Pages
# =====================================================================
def page_menu():
    st.title("Rocket Engine Virtual Thermodynamics Lab")
    st.markdown("An interactive **steady-flow + transient** rocket engine (AME 310, Part F). "
                "Pick where to start; the left rail takes you anywhere, and the bar at the top keeps your saved runs, "
                "mission progress, quiz score and badges one click away.")
    cards = [
        (":material/flag: Mission Mode", "A NASA story campaign: ten chapters from your first test firing to an 'impossible' "
                            "flight engine. Easy → Hard → Extreme → Expert → Impossible.", "Mission Mode"),
        (":material/quiz: Investigations Lab", "Five experiments with charts. Read them, name the major finding, answer the "
                                  "follow-up questions, and score points.", "Investigations Lab"),
        (":material/rocket_launch: Full Engine Lab", "Free play with every component: tanks, pumps, valves, cooling jacket, turbopump, "
                              "chamber and nozzle.", "Free Play · Full Engine Lab"),
        (":material/view_in_ar: Engine Explorer", "Look at each part of the engine: what it does, its equations and "
                                                  "its live values.", "Engine Explorer"),
        (":material/science: Basic Lab", "Just a chamber and a nozzle: learn choking, shocks and over/under-expansion.",
         "Free Play · Basic Lab"),
        (":material/insights: Sweep Mode", "Vary one input and watch every output respond. Great for report figures.", "Sweep Mode"),
        (":material/compare_arrows: Comparison", "Overlay saved runs side by side.", "Comparison Mode"),
        (":material/workspace_premium: Achievements", f"{len(ach.ACHIEVEMENTS)} badges to earn from Free Play, missions and quizzes.",
         "Achievements"),
    ]
    for row in (cards[i:i + 3] for i in range(0, len(cards), 3)):
        cols = st.columns(3)
        for col, (title, text, page) in zip(cols, row):
            with col.container(border=True, key=card_key()):
                st.markdown(menu_art.art_html(page, alt=page), unsafe_allow_html=True)
                st.markdown(f"### {title}")
                st.write(text)
                st.button("Open", key="menu_" + page, use_container_width=True, on_click=go_to, args=(page,))
    with st.expander("What is steady and what is transient in this engine?"):
        st.markdown("**Transient control volumes** (mass and energy stored, changing in time): propellant tanks, "
                    "combustion chamber.  \n**Steady-flow devices** (solved at every instant): pumps, turbine, "
                    "valves, cooling-jacket heat exchanger, injector, nozzle.  \nEvery run can be downloaded as CSV "
                    "from its **Data & checks** tab. The modeling assumptions are on the **Assumptions** page, "
                    "and the benchmark evidence on **Validation & Benchmarks**.")


def _flat_settings(obj, prefix=""):
    """Every setting of a run config as {"nozzle.throat_diameter": value, ...} (named presets by their name)."""
    out = {}
    for f in fields(obj):
        v = getattr(obj, f.name)
        if is_dataclass(v) and hasattr(v, "name"):
            out[prefix + f.name] = v.name
        elif is_dataclass(v):
            out.update(_flat_settings(v, prefix + f.name + "."))
        else:
            out[prefix + f.name] = v
    return out


def _fmt_setting(v):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:.6g}"
    if isinstance(v, tuple):
        return " → ".join(_fmt_setting(x) for x in v)
    return str(v)


def run_settings_table(run_cfg, now_cfg):
    """Settings of the displayed run next to the current controls; changed settings first."""
    then, now = _flat_settings(run_cfg), _flat_settings(now_cfg)
    rows = [{"Setting (SI units)": k, "That run": _fmt_setting(v), "Now": _fmt_setting(now.get(k)),
             "Changed": now.get(k) != v} for k, v in then.items()]
    rows.sort(key=lambda r: not r["Changed"])
    return pd.DataFrame(rows)


def _df_full_width() -> dict[str, str | bool]:
    """Full-width st.dataframe kwargs without triggering 1.50 width deprecation on 1.41+."""
    p = inspect.signature(st.dataframe).parameters.get("use_container_width")
    return {"width": "stretch"} if p is None or p.default is None else {"use_container_width": True}


def results_header(res, cfg, key, button):
    """Save action for the displayed run, plus a "Previous run" notice when the controls no longer match it."""
    stale = cfg != res.config
    left, right = st.columns([2, 4])
    save_button(left, res, key)
    if stale:
        right.warning(f"**Previous run** · these results (and *Save for comparison*) come from the settings you "
                      f"last ran, not the controls above. Press **{button}** to update them.",
                      icon=":material/history:")
        with right.expander("Settings that produced these results", icon=":material/list_alt:"):
            if ss.get("light"):            # the data grid cannot follow the app's own light theme: use its table
                render_table(run_settings_table(res.config, cfg), max_height=320)
            else:
                st.dataframe(run_settings_table(res.config, cfg), hide_index=True, **_df_full_width())
    return stale


def run_bar(label, key):
    """Big primary action button + reset, side by side."""
    b1, b2, _ = st.columns([2, 1, 3])
    go = b1.button(label, icon=":material/play_arrow:", type="primary", key=key + "_go", use_container_width=True)
    reset = b2.button("Clear results", icon=":material/restart_alt:", key=key + "_reset", use_container_width=True)
    return go, reset


def page_basic():
    st.header("Basic Lab · chamber + nozzle")
    st.caption("Free play: nothing is locked and there is no score. Change the controls, run, and save runs for "
               "Comparison Mode.")
    cfg = basic_controls("fp_")
    go, reset = run_bar("Run simulation", "fp")
    busy = st.container()          # always here: holds the spinner, so the results below never shift
    if go:
        with busy, st.spinner("Integrating the chamber equations…"):
            ss.last_basic = run_basic(cfg)
            record_run(ss.last_basic, "Free Play · Basic Lab")
    if reset:
        ss.last_basic = None
    if ss.last_basic is not None:
        results_header(ss.last_basic, cfg, "fp", "Run simulation")
        show_basic(ss.last_basic, "fp", dict(prefix="fp_"))
    else:
        st.info("Set the controls above, then press **Run simulation**.")


def page_full():
    st.header("Full Engine Lab · every component")
    st.caption("Free play: nothing is locked and there is no score. The live preview shows where the engine will "
               "settle as you move the controls; **Ignite** runs the full start-up, burn and shutdown.")
    cfg = full_controls("fe_")
    go, reset = run_bar("Ignite", "fe")
    busy = st.container()          # always here: holds the spinner, so the results below never shift
    if go:
        with busy, st.spinner("Simulating start-up, burn and shutdown…"):
            ss.last_full = run_full(cfg)
            record_run(ss.last_full, "Free Play · Full Engine Lab")
        ss.asm_applied = None
        ss._asm_msg = None
    if reset:
        ss.last_full = None
        ss.asm_applied = None
        ss._asm_msg = None
    if ss.last_full is not None:
        results_header(ss.last_full, cfg, "fe", "Ignite")
        show_full(ss.last_full, "fe", dict(prefix="fe_"))
    else:
        st.info("Set the controls above, then press **Ignite**.")


# ---------------------------------------------------------------- Mission Mode: the campaign
def _tier_badge(tier_key):
    t = campaign.TIER_BY_KEY[tier_key]
    return (f"<span style='background:{t.color};color:white;padding:2px 10px;border-radius:999px;"
            f"font-size:0.8rem;font-weight:600'>{t.name.upper()}</span>")


def _say(speaker, text):
    name, avatar = campaign.CHARACTERS[speaker]
    with st.chat_message("assistant", avatar=avatar):
        st.markdown(f"**{name}**  \n{text}")


def page_missions():
    cleared = ss.setdefault("cleared", {})          # mission key -> best score
    st.header(f"Mission Control · {campaign.PROGRAM}")
    with st.expander("The story so far", expanded=not cleared, icon=":material/auto_stories:"):
        st.markdown(campaign.INTRO)
        st.caption(campaign.DISCLAIMER)
    free = st.toggle("Instructor mode: unlock every chapter", key="free_levels",
                     help="For demos and grading: play any chapter without clearing the earlier ones.")
    track = st.radio("Track", ["Campaign chapters", "Flight Missions (optional)"], horizontal=True, key="ms_track",
                     help="Flight Missions fly a whole launcher to orbit with a simple flight model. They are optional "
                          "and kept apart from the campaign's progress and score.")
    if track.startswith("Flight"):
        flight_track()
        return

    # ---- campaign map: one column per difficulty tier
    levels = campaign.LEVELS
    if "level" not in ss or not campaign.unlocked(set(cleared), [lv.mission for lv in levels].index(ss.level), free):
        nxt = next((i for i, lv in enumerate(levels) if lv.mission not in cleared), len(levels) - 1)
        ss.level = levels[nxt].mission
    cols = st.columns(len(campaign.TIERS))
    for tier, col in zip(campaign.TIERS, cols):
        with col.container(border=True, key=card_key()):
            st.markdown(_tier_badge(tier.key), unsafe_allow_html=True)
            st.caption(tier.blurb)
            for i, lv in enumerate(levels):
                if lv.tier != tier.key:
                    continue
                open_ = campaign.unlocked(set(cleared), i, free)
                icon = (":material/check_circle:" if lv.mission in cleared
                        else (":material/play_circle:" if open_ else ":material/lock:"))
                score = f" · {cleared[lv.mission]:.0f}" if lv.mission in cleared else ""
                label = f"{lv.chapter.split(' · ')[1]}{score}"
                if st.button(label, icon=icon, key="lvl_" + lv.mission, disabled=not open_, use_container_width=True,
                             type="primary" if lv.mission == ss.level else "secondary"):
                    ss.level = lv.mission
                    st.rerun()

    # ---- the selected chapter
    lv = campaign.LEVEL_BY_MISSION[ss.level]
    key, mis = lv.mission, MISSIONS[lv.mission]
    full = mis.kind == "full"
    st.divider()
    st.markdown(f"## {lv.chapter} &nbsp; {_tier_badge(lv.tier)}", unsafe_allow_html=True)
    _say(lv.speaker, lv.briefing)
    a, b = st.columns([3, 2])
    with a.container(border=True, key=card_key()):
        st.markdown(":material/checklist: **Objectives** (all must be met)")
        st.markdown("\n".join(f"- {g}" for g in mis.goals))
    with b.container(border=True, key=card_key()):
        st.metric("Your best score", f"{cleared[key]:.1f} / 100" if key in cleared else "not cleared yet")
        with st.expander("Hints", icon=":material/lightbulb:"):
            for h in mis.hints:
                st.write("• " + h)
    with st.expander("Full technical brief", icon=":material/description:"):
        st.markdown(mis.briefing)

    parts = mis.build == "parts"
    if parts:
        cfg = mission_parts_build(key)
    else:
        cfg = (full_controls if full else basic_controls)("ms_" + key, locked=mis.locked)
    go = st.button("Attempt mission", icon=":material/rocket_launch:", type="primary", key="attempt_" + key,
                   disabled=cfg is None)
    busy = st.container()          # always here: holds the spinner, so the results below never shift
    if go:
        with busy, st.spinner("Running the test…"):
            try:
                res = run_full(cfg) if full else run_basic(cfg)
                out = mis.evaluate(res)
            except Exception as e:                      # never leave the player with a stack trace
                st.error(f"The simulation could not run with these settings: {e}")
                return
        attempts = ss.setdefault("attempts", {})
        attempts[key] = attempts.get(key, 0) + 1
        ss.last_mission = (key, res, out, attempts[key])
        record_run(res, f"Mission Mode · {lv.chapter}")
        if out.passed and attempts[key] == 1:
            ss.setdefault("first_try", set()).add(key)
        if out.passed:
            first = key not in cleared
            cleared[key] = max(cleared.get(key, 0.0), out.score)
            ss.just_cleared = key if first else None
            st.rerun()                                  # refresh the map and the score tile

    if not (ss.get("last_mission") and ss.last_mission[0] == key):
        st.caption("No attempt yet for this chapter.")
        return
    _, res, out, n_try = ss.last_mission
    n_ok = sum(o.ok for o in out.objectives)
    if out.passed:
        if ss.get("just_cleared") == key:
            st.balloons()
            ss.just_cleared = None
        st.success(f"MISSION COMPLETE (attempt {n_try}) · score {out.score:.1f} / 100", icon=":material/check_circle:")
        _say(lv.speaker, lv.debrief)
        i = [x.mission for x in levels].index(key)
        if i + 1 < len(levels):
            nxt = levels[i + 1]
            if st.button(f"▶️ Next: {nxt.chapter}", type="primary", key="next_" + key):
                ss.level = nxt.mission
                st.rerun()
        else:
            st.markdown("### :material/emoji_events: Campaign complete. You are the program's Chief Engineer.")
    else:
        st.error(icon=":material/cancel:", body=f"NOT YET (attempt {n_try}): {n_ok} of {len(out.objectives)} objectives met. Adjust and try again.")
    render_table([{"Status": bool(o.ok), "Objective": o.name, "Required": o.target,
                   "Your engine": o.actual} for o in out.objectives], status_labels=("Met", "Missed"))
    st.caption(("Score: " if out.passed else "Score if all objectives were met: ") + out.score_text)
    for tip in out.tips:
        st.markdown(":material/lightbulb: " + tip)
    a, b = st.columns([1, 2])
    tag = "passed" if out.passed else "missed"
    save_button(a, res, "ms_" + key, f"{lv.chapter.split(' · ')[0]} · attempt {n_try} ({tag})")
    b.caption("Save a failing and a passing attempt, then open Comparison Mode to see exactly what changed.")
    st.divider()
    status = dict(title=(f"MISSION COMPLETE · score {out.score:.1f}" if out.passed else
                         f"NOT YET · {n_ok} of {len(out.objectives)} objectives met"), ok=bool(out.passed))
    (show_full if full else show_basic)(res, "ms_" + key, dict(prefix=None if parts else "ms_" + key,
                                                               locked=mis.locked, targets=GAUGE_TARGETS.get(key),
                                                               status=status))


def flight_track():
    """Optional Flight Missions: low Earth orbit, geostationary orbit and a payload delivery."""
    done = ss.setdefault("flight_cleared", {})            # separate from the campaign's progress
    keys = list(fm.MISSIONS)
    ss.setdefault("flight_level", keys[0])
    st.markdown("### :material/rocket_launch: Flight Missions")
    st.caption("After the engine campaign: fly a whole launcher. These missions use an educational flight model "
               "(scripted guidance, impulsive orbit burns); see *Educational approximations* below.")
    for col, k_ in zip(st.columns(len(keys)), keys):
        m_ = fm.MISSIONS[k_]
        with col.container(border=True, key=card_key()):
            st.markdown(f"**{m_.title}**")
            st.caption(" · ".join(m_.goals[:2]))
            icon = ":material/check_circle:" if k_ in done else ":material/play_circle:"
            label = f"{'Best ' + format(done[k_], '.0f') if k_ in done else 'Open'}"
            if st.button(label, icon=icon, key="fm_pick_" + k_, use_container_width=True,
                         type="primary" if ss.flight_level == k_ else "secondary"):
                ss.flight_level = k_
                st.rerun()
    key = ss.flight_level
    m = fm.MISSIONS[key]
    st.divider()
    st.markdown(f"## {m.title}")
    _say(m.speaker, m.briefing)
    a, b = st.columns([3, 2])
    with a.container(border=True, key=card_key()):
        st.markdown(":material/checklist: **Objectives** (all must be met)")
        st.markdown("\n".join(f"- {g}" for g in m.goals))
    with b.container(border=True, key=card_key()):
        st.markdown(":material/lock: **Set by the mission**")
        st.markdown("\n".join(f"- {k_}: {v}" for k_, v in m.fixed.items()))
    st.markdown("#### :material/tune: Your flight plan")
    choices = {}
    cols = st.columns(len(m.choices))
    for col, c in zip(cols, m.choices):
        wk = f"fm_{key}_{c.key}"
        if c.kind == "select":
            choices[c.key] = col.selectbox(c.label, c.options, index=c.options.index(c.default), key=wk,
                                           help=c.help or None)
        else:
            choices[c.key] = col.slider(c.label, float(c.lo), float(c.hi), float(c.default), float(c.step), key=wk,
                                        help=c.help or None)
    launch = st.button("Launch", icon=":material/rocket_launch:", type="primary", key="fm_launch_" + key)
    busy = st.container()          # always here: holds the spinner, so the results below never shift
    if launch:
        with busy, st.spinner("Flying the mission…"):
            fr, out = fm.fly(key, choices)
        tries = ss.setdefault("flight_attempts", {})
        tries[key] = tries.get(key, 0) + 1
        ss.flight_last = (key, dict(choices), fr, out, tries[key])
        if out.passed:
            done[key] = max(done.get(key, 0.0), out.score)
            st.rerun()
    last = ss.get("flight_last")
    if not (last and last[0] == key):
        st.caption("No launch yet for this mission.")
    else:
        _, ch, fr, out, n_try = last
        n_ok = sum(o.ok for o in out.objectives)
        if out.passed:
            st.success(f"MISSION COMPLETE (attempt {n_try}) · score {out.score:.1f} / 100",
                       icon=":material/check_circle:")
            _say(m.speaker, m.debrief)
        else:
            st.error(f"NOT YET (attempt {n_try}): {n_ok} of {len(out.objectives)} objectives met.",
                     icon=":material/cancel:")
        if ch != choices:
            st.warning("**Previous launch** · these results come from the plan you launched, not the settings "
                       "above. Press **Launch** to fly the new plan.", icon=":material/history:")
        render_table([{"Status": o.ok, "Objective": o.name, "Target": o.target, "Achieved": o.actual, "Why": o.why}
                      for o in out.objectives], status_labels=("Met", "Missed"))
        st.caption(("Score: " if out.passed else "Score if every objective were met: ") + out.score_text)
        for tip in out.tips:
            st.markdown(":material/lightbulb: " + tip)
        st.markdown("#### :material/flight_takeoff: Launch replay")
        status = dict(title=(f"MISSION COMPLETE · score {out.score:.1f}" if out.passed else
                             f"NOT YET · {n_ok} of {len(out.objectives)} objectives met"), ok=bool(out.passed))
        launch_replay(None, "fm_" + key, dict(status=status), flight=fr)
        st.markdown("#### :material/compare_arrows: One choice, two results")
        desc, alt = m.what_if(ch)
        fr2, out2 = fm.fly(key, alt)
        cmp = pd.DataFrame({"Your launch": fm.summary(fr), f"What if: {desc}": fm.summary(fr2)})
        cmp.loc["Mission"] = ["passed" if out.passed else "not yet", "passed" if out2.passed else "not yet"]
        render_table(cmp, index_label="Result")
        st.caption("The same flight model run twice, changing only that one choice.")
    with st.expander("Educational approximations in the flight model", icon=":material/science:"):
        st.markdown("\n".join(f"- {a_}" for a_ in fm.ASSUMPTIONS))


# ---------------------------------------------------------------- achievements
PROGRESS_SOURCE = {ach.MISSIONS: "Mission Mode", ach.QUIZ: "Investigations Lab", ach.LAB: "Lab"}


def award(keys, source):
    """Unlock achievements (first time only) and queue a pop-up for each new one."""
    got = ss.setdefault("achievements", {})
    for k in keys:
        if k not in got:
            got[k] = {"when": datetime.now().strftime("%H:%M"), "where": source}
            ss.setdefault("new_badges", []).append(k)


def record_run(res, source):
    """Every simulation (Free Play or a mission attempt) counts toward achievements."""
    ss.n_runs = ss.get("n_runs", 0) + 1
    ss.latest_run = {"res": res, "source": source, "seq": ss.n_runs}   # what the top bar shows
    award(ach.check_run(res), source)


def check_progress_achievements():
    keys = ach.check_progress(ss.get("cleared", {}), ss.get("first_try", set()), ss.get("quiz", {}),
                              _all_questions(), len(ss.saved_runs), ss.get("n_runs", 0))
    for k in keys:
        award([k], PROGRESS_SOURCE.get(ach.BY_KEY[k].category, "Lab"))


def announce_new_badges():
    for k in ss.pop("new_badges", []):
        a = ach.BY_KEY[k]
        st.toast(f"**Achievement unlocked:** {a.icon} {a.title}", icon=":material/workspace_premium:")


def _badge_card(a, info):
    """One achievement tile: full colour once unlocked, muted with a hint while locked."""
    icon = html.escape(a.icon)
    title = html.escape(a.title)
    if info:
        when = html.escape(info["when"])
        where = html.escape(info["where"])
        desc = html.escape(a.description)
        body = (f"<div class='ach-icon'>{icon}</div>"
                f"<div class='ach-title'>{title}</div>"
                f"<div class='ach-desc'>{desc}</div>"
                f"<div class='ach-meta'>&#x2714; unlocked {when} &middot; {where}</div>")
        cls = "unlocked"
    else:
        hint = html.escape(a.hint)
        body = (f"<div class='ach-icon'>{icon}</div>"
                f"<div class='ach-title'>{title} <span class='ach-tag'>&middot; locked</span></div>"
                f"<div class='ach-hint'>How: {hint}</div>")
        cls = "locked"
    st.markdown(f"<div class='ach-card {cls}'>{body}</div>", unsafe_allow_html=True)


def _achievement_css(dark: bool) -> str:
    """Theme-aware CSS for the Achievements category tabs and badge cards."""
    if dark:
        tab_bg, tab_bd, tab_ink, shadow = "#161b26", "#334155", "#cbd5e1", "none"
        tab_hbg, tab_hbd = "#1e2536", "#64748b"
        tab_abg, tab_abd, tab_aink, ring = "rgba(14,165,233,0.18)", "#38bdf8", "#f0f9ff", "rgba(56,189,248,0.22)"
        u_bg, u_bd = "rgba(16,185,129,0.14)", "rgba(52,211,153,0.55)"
        u_ink, u_desc, desc_op, u_meta = "#f1f5f9", "#cbd5e1", "1", "#34d399"
        l_bg, l_bd = "#161b26", "#334155"
        l_title, l_hint, hint_op = "#cbd5e1", "#94a3b8", "1"
    else:
        tab_bg, tab_bd, tab_ink = "rgba(148,163,184,0.08)", "rgba(100,116,139,0.35)", "inherit"
        shadow = "0 1px 2px rgba(15,23,42,0.05)"
        tab_hbg, tab_hbd = "rgba(148,163,184,0.16)", "#64748b"
        tab_abg, tab_abd, tab_aink, ring = "rgba(2,132,199,0.10)", "#0284c7", "#0284c7", "rgba(2,132,199,0.16)"
        u_bg, u_bd = "rgba(34,197,94,0.10)", "#22c55e"
        u_ink, u_desc, desc_op, u_meta = "inherit", "inherit", "0.78", "#15803d"
        l_bg, l_bd = "rgba(148,163,184,0.08)", "rgba(100,116,139,0.38)"
        l_title, l_hint, hint_op = "inherit", "inherit", "0.70"
    s = ".st-key-ach_tabs"
    return (
        f"<style>"
        f"{s} [data-baseweb='tab-list']{{gap:0.75rem;flex-wrap:wrap;padding:0.25rem 0 0.65rem 0;"
        f"border-bottom:none !important;}}"
        f"{s} [data-baseweb='tab-highlight'],{s} [data-baseweb='tab-border']{{display:none !important;}}"
        f"{s} button[data-baseweb='tab']{{flex:1 1 200px;min-height:3.4rem;padding:0.75rem 1.25rem;"
        f"border-radius:12px;border:1.5px solid {tab_bd} !important;background:{tab_bg} !important;"
        f"color:{tab_ink} !important;justify-content:center;box-shadow:{shadow};"
        f"transition:border-color .12s ease,background-color .12s ease,box-shadow .12s ease;}}"
        f"{s} button[data-baseweb='tab'] p,{s} button[data-baseweb='tab'] span"
        f"{{font-size:1.04rem !important;font-weight:600 !important;line-height:1.3 !important;margin:0 !important;}}"
        f"{s} button[data-baseweb='tab']:hover{{border-color:{tab_hbd} !important;"
        f"background:{tab_hbg} !important;color:{tab_aink} !important;}}"
        f"{s} button[data-baseweb='tab'][aria-selected='true']{{border:2px solid {tab_abd} !important;"
        f"background:{tab_abg} !important;color:{tab_aink} !important;box-shadow:0 0 0 3px {ring};}}"
        f"{s} .ach-card{{border-radius:14px;padding:15px;min-height:158px;margin-bottom:12px;"
        f"display:flex;flex-direction:column;color:{u_ink};}}"
        f"{s} .ach-card.unlocked{{border:2px solid {u_bd};background:{u_bg};}}"
        f"{s} .ach-card.locked{{border:2px dashed {l_bd};background:{l_bg};color:{l_title};}}"
        f"{s} .ach-icon{{font-size:2.1rem;line-height:1;}}"
        f"{s} .ach-card.locked .ach-icon{{filter:grayscale(1);opacity:0.42;}}"
        f"{s} .ach-title{{font-weight:700;margin-top:8px;line-height:1.3;}}"
        f"{s} .ach-card.locked .ach-title{{opacity:0.74;}}"
        f"{s} .ach-tag{{font-weight:400;font-size:0.75rem;opacity:0.8;}}"
        f"{s} .ach-desc{{font-size:0.85rem;line-height:1.4;margin-top:4px;color:{u_desc};opacity:{desc_op};}}"
        f"{s} .ach-hint{{font-size:0.85rem;line-height:1.4;margin-top:4px;color:{l_hint};opacity:{hint_op};}}"
        f"{s} .ach-meta{{font-size:0.76rem;font-weight:600;color:{u_meta};margin-top:auto;padding-top:10px;}}"
        f"</style>"
    )


def page_achievements():
    st.header("Achievements")
    got = ss.get("achievements", {})
    total = len(ach.ACHIEVEMENTS)
    a, b, c = st.columns(3)
    a.metric("Unlocked", f"{len(got)} / {total}")
    b.metric("Simulations run", ss.get("n_runs", 0))
    c.metric("Chapters cleared", f"{len(ss.get('cleared', {}))} / {len(campaign.LEVELS)}")
    st.progress(len(got) / total)
    st.caption("Engineering feats can be earned from **any** run: Free Play (Basic or Full Engine Lab) or a Mission "
               "Mode attempt. Mission, quiz and lab badges come from your progress. Achievements last for this "
               "browser session.")
    show = st.radio("Show", ["All", "Unlocked", "Locked"], horizontal=True, key="ach_filter")
    st.html(_achievement_css(not ss.get("light")))
    cat_icons = {
        ach.FREE: ":material/local_fire_department:",
        ach.MISSIONS: ":material/flag:",
        ach.QUIZ: ":material/quiz:",
        ach.LAB: ":material/science:",
    }
    tab_labels = [
        f"{cat_icons.get(cat, ':material/workspace_premium:')} {cat} "
        f"({sum(x.key in got for x in ach.ACHIEVEMENTS if x.category == cat)}"
        f"/{sum(x.category == cat for x in ach.ACHIEVEMENTS)})"
        for cat in ach.CATEGORIES
    ]
    with st.container(key="ach_tabs"):
        for cat, tab in zip(ach.CATEGORIES, st.tabs(tab_labels)):
            with tab:
                items = [x for x in ach.ACHIEVEMENTS if x.category == cat
                         and (show == "All" or (show == "Unlocked") == (x.key in got))]
                if not items:
                    st.info("Nothing here yet." if show == "Unlocked" else "All unlocked. Nice work!")
                    continue
                for row in range(0, len(items), 4):
                    cols = st.columns(4)
                    for col, x in zip(cols, items[row:row + 4]):
                        with col:
                            _badge_card(x, got.get(x.key))


def page_compare():
    st.header("Comparison Mode")
    if len(ss.saved_runs) < 2:
        st.info("Save at least two runs (from the Basic Lab or the Full Engine Lab) to compare them.")
        return
    labels = [f"{i+1}. {l}" for i, (l, _) in enumerate(ss.saved_runs)]
    chosen = st.multiselect("Runs", labels, default=labels[-2:])
    runs = [ss.saved_runs[labels.index(c)][1] for c in chosen]
    if not runs:
        return
    metrics = [performance.comparison_metrics(r) for r in runs]

    st.markdown("#### Time histories")
    history_tabs(plots.comparison_tabs(runs, chosen), "cmp")

    st.markdown("#### Energy transfer over the whole run")
    st.plotly_chart(plots.energy_comparison(metrics, chosen), theme=None, key="cmp_energy")
    st.caption("Jet kinetic energy = ∫½ṁVe² dt, the useful work the nozzle extracts. Conversion efficiency = jet "
               "kinetic energy ÷ enthalpy into the nozzle. Regenerative-cooling heat returns to the chamber in the fuel, "
               "so it is recycled, not lost; its cost is the pump work.")

    st.markdown("#### Side-by-side numbers")
    fmt = lambda v: "—" if v is None else (v if isinstance(v, str) else f"{float(v):.2f}")
    rows = {}
    for lab, m in zip(chosen, metrics):
        for name, v in m.items():
            rows.setdefault(name, {})[lab] = fmt(v)
    table = pd.DataFrame(rows).T.reindex(columns=chosen).fillna("—")
    if len(chosen) == 2:      # difference column for a two-run comparison
        a, b = metrics
        table["Difference (2nd − 1st)"] = [
            fmt(b[k] - a[k]) if isinstance(a[k], (int, float)) and isinstance(b[k], (int, float)) else "—"
            for k in a]
    render_table(table, index_label="Quantity")
    st.download_button("Download this table (CSV)", export.to_csv(table.reset_index(names="Quantity")),
                       file_name="comparison.csv", mime="text/csv", key="cmp_dl")
    with st.expander("Run settings and design-point values"):
        settings = {}
        for lab, r in zip(chosen, runs):
            for name, v in r.summary().items():
                settings.setdefault(name, {})[lab] = fmt(v)
        render_table(pd.DataFrame(settings).T.reindex(columns=chosen).fillna("—"), index_label="Setting")
    if st.button("Clear saved runs"):
        ss.saved_runs = []
        st.rerun()


def page_sweep():
    st.header("Sweep Mode · one input, many engines")
    st.caption("Pick one input to vary; every other setting stays at the baseline engine (open the panel below to "
               "change it). Each point is the steady operating point (algebraic flow balance, no ODE), so sweeps are "
               "fast.")
    cfg = full_controls("sw_", collapsed=True, preview=False)
    names = list(sweep.PARAMS)
    c1, c2 = st.columns([2, 1])
    param = c1.selectbox("Input to vary", names, key="sw_param")
    p = sweep.PARAMS[param]
    cur = float(p.current(cfg))
    lo, hi = c1.slider("Range", float(p.lo), float(p.hi), (float(p.lo), float(p.hi)), key="sw_rng_" + param)
    n = c2.slider("Points", 3, 40, 15, key="sw_n")
    transient = c2.checkbox("Also run the transient for each point (slower)", key="sw_tr",
                            help="Adds start-up rise time, total impulse and run-average Isp. Needed for inputs such "
                                 "as L* that mostly matter during start-up.")
    if param == "Turbine pressure ratio" and not cfg.turbopump.active:
        st.info("Pick a gas-generator or expander cycle in the baseline engine's Turbopump tab first: with no "
                "turbine this input does nothing.")
    metrics_all = sweep.STEADY_METRICS + (sweep.TRANSIENT_METRICS if transient else [])
    default = ["Isp [s]", "Thrust [kN]", "Max wall temperature [K]", "Pump power [kW]"]
    metrics = st.multiselect("Plot", metrics_all, default=default + (["Rise time to 90% p_c [ms]"] if transient else []),
                             key="sw_metrics")
    vals = tuple(np.unique(np.round(np.linspace(lo, hi, n), 6)))
    if p.integer:
        vals = tuple(sorted({int(round(v)) for v in vals}))
    with st.spinner(f"Solving {len(vals)} operating points…" + (" (with transients)" if transient else "")):
        rows = run_sweep_cached(cfg, param, vals, transient)
    st.caption(f"Baseline value of this input: **{cur:g}**" if param != "Altitude [km]" else
               "Altitude replaces the baseline ambient pressure for every point.")
    if metrics:
        limits = {"Max wall temperature [K]": (cfg.jacket.T_wall_limit, "wall limit"),
                  "Fuel out of jacket [K]": (cfg.propellant.fuel.T_limit, "fuel limit")}
        speed = playback_speed("sw", sweep=True)
        st.caption("▶ Play grows the curves one operating point at a time as the input increases (each point is a "
                   "steady state, so the slider is the input, not time).")
        fig = plots.sweep_figure(rows, param, metrics, limits)
        plots.add_playback(fig, values=[r[param] for r in rows], frame_ms=plots.SWEEP_POINT_MS, speed=speed,
                           prefix=plots._label(param) + " = ", fmt="{:g}")
        st.plotly_chart(fig, theme=None, key="sw_fig")
    bad = [r[param] for r in rows if not r["Channels fit"]]
    if bad:
        st.warning(f"Cooling channels do not fit around the throat at {param} = {', '.join(f'{v:g}' for v in bad)}.")
    df = export.rows_frame(rows)
    # columns that are zero or empty at every point (e.g. turbine power with no turbopump) only add width
    unused = [c for c in df.columns if c != param and pd.api.types.is_numeric_dtype(df[c])
              and not pd.api.types.is_bool_dtype(df[c]) and not df[c].fillna(0).astype(float).any()]
    h1, h2 = st.columns([3, 2], vertical_alignment="bottom")
    h1.markdown(f"**Results** · {len(df)} operating points")
    show_all = h2.toggle("Show every output", key="sw_table_all",
                         help="Off: the input and the outputs picked under Plot. On: every output (the CSV always "
                              "has all of them).")
    shown = [c for c in df.columns if c not in unused] if show_all else [param, *metrics]
    render_table(df[shown], compact=True)
    if show_all and unused:
        st.caption("Hidden because they are zero for this engine at every point: " + ", ".join(
            plots._label(c) for c in unused) + ".")
    st.download_button("Download sweep (CSV)", export.to_csv(df), file_name="sweep.csv", mime="text/csv",
                       key="sw_dl")
    st.caption("Report ideas: O/F sweep (LOX valve) for peak Isp vs peak flame temperature · channel count or "
               "height vs wall temperature and pump power · expansion ratio at several altitudes · film fraction vs "
               "wall temperature and Isp cost · L* vs start-up time (tick the transient box).")


# ---------------------------------------------------------------- Investigations Lab
def _inv_tables(name, d):
    """(figure, findings text, {table name: DataFrame}) for one investigation."""
    if name.startswith("1"):
        sweep_rows = d["valve_sweep"]
        best = max(sweep_rows, key=lambda r: r["isp"])
        text = (f"Best Isp at O/F ≈ **{d['best_isp_of']:.2f}** ({d['best_isp']:.1f} s at {d['map_p_c_bar']:.1f} bar), "
                f"fuel-rich of the hottest flame (O/F ≈ {d['peak_T_of']:.2f}, {d['peak_T']:.0f} K): exhaust velocity "
                "scales with √(T/M), and fuel-rich exhaust has lighter molecules. ")
        if best is sweep_rows[-1]:
            # Isp still rising at the end of the sweep: the valve cannot open far enough to reach the best O/F
            text += (f"Sweeping the LOX valve, Isp is still rising at fully open ({best['isp']:.1f} s, "
                     f"O/F {best['of']:.2f}): with these pump pressures the valves alone cannot reach the best O/F of "
                     f"{d['best_isp_of']:.2f}. Closing the LOX valve lowers O/F, cooling the flame and the wall "
                     "but costing Isp and thrust; reaching the optimum would take a higher LOX pump pressure "
                     "or a smaller fuel valve opening.")
        else:
            text += (f"Sweeping the LOX valve, the whole engine peaks at {best['isp']:.1f} s with the valve "
                     f"{best['ox_valve_pct']}% open (O/F {best['of']:.2f}); opening it further raises thrust and wall "
                     "temperature but lowers Isp.")
        return plots.inv_mixture_figure(d), text, {"valve_sweep": pd.DataFrame(d["valve_sweep"]),
                                                   "isp_vs_of_map": pd.DataFrame(d["map"])}
    if name.startswith("2"):
        rows = d
        parts, deltas = [], {}
        for p in dict.fromkeys(r["propellant"] for r in rows):
            rg = next(r for r in rows if r["propellant"] == p and r["cooling"] == "regen")
            no = next(r for r in rows if r["propellant"] == p and r["cooling"] == "none")
            disp = rg["isp"] - no["isp"]
            deltas[p] = disp
            parts.append(f"{p}: {no['Twg_max']:.0f} K bare → {rg['Twg_max']:.0f} K cooled "
                         f"(fuel +{rg['T_fuel_out'] - no['T_fuel_out']:.0f} K, Isp {disp:+.1f} s)")
        lowered = [p for p, dv in deltas.items() if dv < 0]
        note = (f"for {', '.join(lowered)} the jacket pressure drop lowers Isp ({min(deltas.values()):+.1f} s)"
                if lowered else f"all combinations shift within {min(deltas.values()):+.1f} to {max(deltas.values()):+.1f} s")
        text = ("Without a jacket the wall floats to the gas recovery temperature and would melt. With it, "
                "the wall stays hundreds of kelvin cooler and the heat goes back into the chamber in the fuel; the "
                "cost is pressure drop and pump power. Isp changes by only a few seconds "
                f"({min(deltas.values()):+.1f} to {max(deltas.values()):+.1f} s), and the sign depends on the "
                f"propellant ({note}).  \n" + "  \n".join(parts))
        return plots.inv_cooling_figure(rows), text, {"cooling": pd.DataFrame(rows)}
    if name.startswith("3"):
        ok = [r for r in d["count"] if r["fits"] and r["Twg_max"] <= r["wall_limit"]]
        c_lo, c_hi = d["count"][0], d["count"][-1]
        h_lo, h_hi = d["height"][0], d["height"][-1]
        h_opt = min(d["height"], key=lambda r: r["Twg_max"])
        text = ("Channel count is a trade-off with an optimum. Fewer channels mean less total flow area, so the coolant "
                "runs faster (higher $h_c$), but each channel serves a wider strip of wall and Δp ∝ v² climbs. "
                "More "
                "channels add flow area, so the coolant actually slows down, but the closer-spaced ribs add fin area "
                "that carries heat into the fuel; past a point the channels no longer fit around the throat. "
                f"With fixed pump pressures, a higher jacket Δp reduces the fuel flow, so pump power goes down with "
                f"fewer channels ({c_lo['pump_kW']:.0f} kW at {c_lo['n_channels']} channels vs {c_hi['pump_kW']:.0f} kW "
                f"at {c_hi['n_channels']}); the cost of fewer channels shows up as lower flow, chamber pressure and "
                f"thrust, not as higher pump power. Channel height likewise has an optimum ({h_opt['h_mm']:g} mm): "
                f"very short channels have a huge Δp ({h_lo['dp_jacket_bar']:.0f} bar at {h_lo['h_mm']:g} mm), and "
                f"very tall ones lose fin efficiency and slow the coolant ({h_hi['Twg_max']:.0f} K at "
                f"{h_hi['h_mm']:g} mm). "
                + (f"Channel counts that keep the wall under its limit and fit: {ok[0]['n_channels']}–{ok[-1]['n_channels']}."
                   if ok else "No channel count both fits and keeps the wall under its limit at these settings."))
        return plots.inv_channels_figure(d), text, {"channel_count": pd.DataFrame(d["count"]),
                                                    "channel_height": pd.DataFrame(d["height"])}
    if name.startswith("4"):
        best = d["best"]
        eps_max = max(r["eps"] for r in d["rows"])
        lines = []
        for a, b in best.items():
            if b["eps"] == eps_max:      # no interior optimum: Isp still rising at the largest nozzle tested
                lines.append(f"{a}: no optimum. Isp is still rising at ε = {eps_max}, the largest tested "
                             f"({b['isp']:.1f} s)" + (": in vacuum $p_a = 0$, so a bigger nozzle always helps "
                                                       "(limited in practice by size and weight)" if b["pa_bar"] == 0
                                                       else ""))
            else:
                lines.append(f"{a}: best ε = {b['eps']} → {b['isp']:.1f} s")
        text = ("At each altitude with air around it, Isp peaks near the expansion ratio where exit pressure "
                "matches ambient ($p_e = p_a$), and that best $\\varepsilon$ grows as $p_a$ falls. "
                "✕ markers flag separation "
                "risk ($p_e < 0.4\\,p_a$).  \n" + "  \n".join(lines))
        return plots.inv_expansion_figure(d), text, {"expansion_vs_altitude": pd.DataFrame(d["rows"])}
    rows = d
    ratios = [r["t90_ms"] / r["t90_theory_ms"] for r in rows]
    text = ("The chamber is a storage volume: its filling time constant τ = L*·c*/(R·T0) grows linearly with L*, "
            "independent of chamber pressure. The simulation confirms the proportionality: its rise time is a "
            f"constant **{np.mean(ratios):.2f} × the first-order estimate** at every L* "
            f"(ratio {min(ratios):.2f}–{max(ratios):.2f}), so doubling L* doubles the start-up time. "
            "The simulation is faster than the estimate for two reasons: the estimate assumes an isothermal chamber, "
            "while in the real (adiabatic) chamber the incoming hot gas also compresses and heats the gas already "
            "there; and the chamber starts full of cold gas at 1 atm. "
            "Short L* starts fast but leaves less residence time for complete combustion.")
    return plots.inv_lstar_figure(rows), text, {"lstar": pd.DataFrame(rows)}


def _all_questions():
    return {name: quiz.questions(name, run_investigation(name)) for name in investigations.INVESTIGATIONS}


def quiz_totals():
    """(points earned, points possible) across all five investigation quizzes."""
    answers = ss.get("quiz", {})
    qs = [q for v in _all_questions().values() for q in v]
    return (sum(q.points for q in qs if answers.get(q.qid) == q.answer), sum(q.points for q in qs))


def quiz_block(name, qs):
    """One quiz: each question locks after its first answer (first try counts), then shows why."""
    answers = ss.setdefault("quiz", {})
    got = sum(q.points for q in qs if answers.get(q.qid) == q.answer)
    done = sum(q.qid in answers for q in qs)
    st.markdown(f"### :material/quiz: Quiz · {got} / {quiz.max_points(qs)} points")
    st.progress(done / len(qs), text=f"{done} of {len(qs)} answered · the ★ major-finding question is worth double")
    for i, q in enumerate(qs, 1):
        with st.container(border=True, key=card_key()):
            star = "★ " if q.major else ""
            st.markdown(f"**{star}Q{i} · {q.points} pts**  \n{q.prompt}")
            answered = q.qid in answers
            choice = st.radio("Your answer", list(range(len(q.options))), format_func=lambda j, q=q: q.options[j],
                              index=answers.get(q.qid), key="quiz_" + q.qid, disabled=answered,
                              label_visibility="collapsed")
            if not answered:
                if st.button("Check answer", key="quizbtn_" + q.qid, disabled=choice is None):
                    answers[q.qid] = choice
                    st.rerun()
            elif answers[q.qid] == q.answer:
                st.success(f"Correct! +{q.points} points. {q.explanation}", icon=":material/check_circle:")
            else:
                st.error(f"Not quite. The answer is **{q.options[q.answer]}**. {q.explanation}", icon=":material/cancel:")
    return done == len(qs)


def page_investigations():
    st.header("Investigations Lab")
    got, possible = quiz_totals()
    a, b = st.columns([3, 1])
    a.markdown("Five experiments, each changing one thing about the default engine (LOX/methane, 62 mm throat, "
               "ε = 6, L* = 1.1 m). **Study the charts, then answer the quiz below them.** The ★ question asks for "
               "the major finding. Your first answer counts. You can peek at the full explanation at any time. It "
               "opens automatically when you finish the quiz.")
    b.metric("Your quiz score", f"{got} / {possible}")
    names = list(investigations.INVESTIGATIONS)
    qsets = _all_questions()
    answers = ss.setdefault("quiz", {})
    labels = []
    for name in names:
        n_done = sum(q.qid in answers for q in qsets[name])
        labels.append((":material/check_circle: " if n_done == len(qsets[name]) else "") + name)
    for name, tab in zip(names, st.tabs(labels)):
        with tab:
            d = run_investigation(name)
            fig, text, tables = _inv_tables(name, d)
            st.plotly_chart(fig, theme=None, key="inv_fig_" + name[0])
            finished = quiz_block(name, qsets[name])
            with st.expander("Full explanation" + ("" if finished else " (finish the quiz first, or peek)"),
                             expanded=finished, icon=":material/menu_book:"):
                st.markdown(text)
            with st.expander("Data and downloads", icon=":material/table_view:"):
                cols = st.columns(len(tables) + 1)
                for col, (tname, df) in zip(cols, tables.items()):
                    col.download_button(f"{tname}.csv", export.to_csv(df),
                                        file_name=f"investigation{name[0]}_{tname}.csv", mime="text/csv",
                                        key=f"inv_csv_{name[0]}_{tname}")
                cols[-1].download_button("all data (JSON)",
                                         json.dumps(d, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)),
                                         file_name=f"investigation{name[0]}.json", mime="application/json",
                                         key=f"inv_json_{name[0]}")
                for tname, df in tables.items():
                    st.caption(tname)
                    render_table(df)
                st.caption("Tip: the camera icon on each chart (top right, on hover) saves it as a PNG for a report.")
    if answers and st.button("↺ Reset all quiz answers", key="quiz_reset"):
        ss.quiz = {}
        for k in [k for k in ss if str(k).startswith("quiz_")]:
            del ss[k]
        st.rerun()


# ---------------------------------------------------------------- Validation & Benchmarks
def page_validation():
    st.header("Validation & Benchmarks")
    st.caption("Section 6 of the project brief: thermodynamic relationships, mass and energy conservation and "
               "solver-setting stability, with quantitative evidence.")

    st.markdown("#### 1 · Gas dynamics vs published γ = 1.4 tables")
    render_table(validation.gas_dynamics_benchmarks())
    st.markdown("#### 2 · Combustion table vs NASA CEA")
    render_table(validation.combustion_benchmarks())
    st.caption("The model's c* is frozen-γ (calorically perfect gas), which is why it sits a few % under CEA's "
               "equilibrium value.")
    st.markdown("#### 3 · Standard atmosphere vs the 1976 tables")
    render_table(validation.atmosphere_benchmarks())

    st.markdown("#### 4 · Conservation across operating points")
    st.caption("Every mass/energy check from the labs, on 15 different engines: all three propellants with and "
               "without cooling, both power cycles, film cooling, a climb, a mid-burn throttle, and the Basic Lab "
               "feed modes.")
    if st.button("▶ Run the conservation suite (~5 s)", key="val_cons") or ss.get("val_cons_done"):
        ss.val_cons_done = True
        with st.spinner("Simulating 15 engines…"):
            rows = run_conservation_suite()
        df = pd.DataFrame(rows)
        n_ok = int(df["Pass"].sum())
        (st.success if n_ok == len(df) else st.error)(
            f"{n_ok} of {len(df)} checks pass · worst relative error {df['Relative error'].max():.1e}")
        render_table(df, num_cols=("Relative error",))
        st.download_button("conservation_suite.csv", export.to_csv(df), file_name="conservation_suite.csv",
                           mime="text/csv", key="val_cons_dl")

    st.markdown("#### 5 · Solver-setting sensitivity")
    st.caption("The same engine integrated with loose and tight tolerances, and with coarse and fine output grids. "
               "Results that change by less than 0.1% show the answer comes from the physics, not the solver. "
               "Uses your most recent Free Play run, or the default engine if you have not run one.")
    c1, c2 = st.columns(2)
    if c1.button("▶ Full Engine tolerance study", key="val_full"):
        cfg = ss.last_full.config if ss.last_full is not None else investigations.base_cfg()
        with st.spinner("Running four simulations…"):
            ss.val_full_rows = run_solver_study("full", cfg)
    if c2.button("▶ Basic Lab tolerance study", key="val_basic"):
        cfg = (ss.last_basic.config if ss.last_basic is not None
               else EngineConfig(GASES[RP1_PRODUCTS], NozzleGeometry(0.06, 8.0)))
        with st.spinner("Running two simulations…"):
            ss.val_basic_rows = run_solver_study("basic", cfg)
    for label, k in (("Full Engine", "val_full_rows"), ("Basic Lab", "val_basic_rows")):
        if ss.get(k):
            st.caption(label)
            render_table(ss[k])


ASSUMPTIONS = [
    ("Gas", ":material/bubble_chart:",
     "Calorically perfect ideal gas. In the Full Engine Lab its γ, molar mass M and flame temperature come from a "
     "chemical-equilibrium table versus mixture ratio O/F (Cantera, GRI-Mech 3.0 thermo, liquid reactants, 50 bar); "
     "composition is frozen through the nozzle.",
     [r"p = \rho R T, \qquad R = \frac{R_u}{M}, \qquad c_p = \frac{\gamma R}{\gamma - 1}"]),
    ("Combustion", ":material/local_fire_department:",
     "Instantaneous and complete to equilibrium on injection: no kinetics, droplets or ignition delay. Outside the "
     "tabulated O/F range the excess propellant is treated as inert.",
     [r"T_{flame},\ \gamma,\ M = f(O/F), \qquad c^* = \frac{\sqrt{R\,T_c}}{\Gamma}, \quad "
      r"\Gamma = \sqrt{\gamma}\left(\frac{2}{\gamma+1}\right)^{\frac{\gamma+1}{2(\gamma-1)}}"]),
    ("Chamber & tanks (transient control volumes)", ":material/propane_tank:",
     "Uniform state, negligible velocity (static = stagnation), kinetic and potential energy neglected. Liquid "
     "propellants are incompressible with constant properties.",
     [r"\frac{dm_c}{dt} = \dot m_{in} - \dot m_{noz}, \qquad \frac{dU_c}{dt} = \dot H_{in} - \dot m_{noz} c_p T_c "
      r"+ \dot Q", r"\frac{dm_{tank}}{dt} = -\dot m - \dot m_{gg}"]),
    ("Pumps (SSSF)", ":material/water_pump:",
     "Incompressible; the discharge pressure is set directly. Tank pressure 3 bar.",
     [r"\dot W_{pump} = \frac{\dot m\,\Delta p}{\rho\,\eta_p}"]),
    ("Turbopump (SSSF)", ":material/settings:",
     "Optional power cycle that drives the pumps; adiabatic ideal-gas turbine. Gas generator: extra propellant burnt "
     "fuel-rich (representative drive-gas properties), drawn from the tanks and dumped, sized each instant so the "
     "delivered turbine power equals the pump power; its exhaust thrust is neglected. Expander: jacket-heated fuel "
     "(ideal-gas vapour for the turbine, liquid for the line hydraulics) expands through a fixed pressure ratio in the "
     "fuel line. Power balance only: no shaft inertia; the pump pressures stay as set and the app reports whether the "
     "turbine could sustain them.",
     [r"w_t = \eta_t\, c_p\, T_{in}\left[1 - PR^{-(\gamma-1)/\gamma}\right], \qquad "
      r"\eta_m \dot W_{turbine} = \dot W_{pumps}"]),
    ("Mixing valves & injector (SSSF)", ":material/valve:",
     "Orifices; valve opening scales the area linearly. An optional mid-burn event closes both valves to a set "
     "fraction of their opening over one stroke time.",
     [r"\Delta p = \frac{\dot m^2}{2\rho\,(C_d A)^2}"]),
    ("Cooling jacket (SSSF heat exchanger)", ":material/ac_unit:",
     "1-D radial resistances: Bartz gas-side coefficient, wall conduction, Dittus–Boelter coolant side with the rib "
     "fin effect; Darcy friction for the pressure drop; constant coolant properties, no boiling. The wall is "
     "quasi-steady (a thin liner responds in ~10 ms). All wall heat is charged to the chamber and returned by the fuel, "
     "so it cancels in the chamber energy balance. Bartz is known to over-predict throat heat flux.",
     [r"q'' = \frac{T_{aw} - T_{cool}}{1/h_g + t_w/k_w + 1/h_{c,\mathrm{eff}}}, \qquad "
      r"\dot m_f\, c_p\, dT_{cool} = q''\, dA"]),
    ("Film cooling", ":material/water_drop:",
     "A share F of the fuel is sprayed on the wall and does not burn: the core burns at a leaner O/F and the film joins "
     "the chamber gas as inert vapour (its Isp cost). The wall sees an effective recovery temperature that decays with "
     "wetted distance s from the injector: a simplified correlation for trends, not design.",
     [r"T_{aw,\mathrm{eff}} = T_{aw} - \eta_f\,(T_{aw} - T_{film}), \qquad "
      r"\eta_f = \frac{1}{1 + 0.05\,(s/D_t)\,F^{-0.8}}"]),
    ("Nozzle (SSSF)", ":material/air:",
     "1-D, steady, adiabatic, isentropic except one normal shock; quasi-steady coupling to the chamber (nozzle "
     "residence time ≪ chamber filling time). Separation ($p_e < 0.4\\,p_a$) is flagged, not modelled. Conical "
     "divergence "
     "loss on the momentum thrust (switchable in the Chamber & nozzle controls).",
     [r"\dot m = \frac{p_c A_t}{c^*}, \qquad F = \lambda\, \dot m V_e + (p_e - p_a) A_e, \qquad "
      r"\lambda = \frac{1 + \cos\alpha}{2}, \qquad I_{sp} = \frac{F}{\dot m g_0}"]),
    ("Atmosphere", ":material/public:",
     "U.S. Standard Atmosphere 1976 to 86 km (vacuum above). A climb is a prescribed linear altitude rise while the "
     "valves are open: a time-compressed ascent with no vehicle dynamics.",
     [r"p(h) = p_b\left[1 + \frac{a\,(h - h_b)}{T_b}\right]^{-g_0/(R a)} \quad (a = 0:\ "
      r"p = p_b\, e^{-g_0 (h - h_b)/(R T_b)})"]),
    ("Basic Lab hot-gas presets", ":material/science:",
     "Flame temperature, molar mass and γ from the same Cantera equilibrium table as the Full Engine Lab, at a typical "
     "mixture ratio.", []),
    ("Flow direction", ":material/block:", "No reverse flow through valves, injector or nozzle.", []),
    ("Numerics", ":material/calculate:",
     "ODEs integrated with SciPy's stiff solvers (BDF → Radau → LSODA fallback), piecewise across valve events; nozzle "
     "regimes from closed-form relations and Brent root finding; the steady operating point from an algebraic flow "
     "balance.", []),
]


def page_assumptions():
    st.header("Modeling assumptions & equations")
    st.caption("Every component's assumptions and the equations the simulator solves for it. "
               "The Engine Explorer shows the same parts with live values.")
    for row in range(0, len(ASSUMPTIONS), 2):
        cols = st.columns(2, gap="medium")
        for col, (title, icon, text, eqs) in zip(cols, ASSUMPTIONS[row:row + 2]):
            with col.container(border=True, key=card_key()):
                st.markdown(f"#### {icon} {title}")
                st.write(text)
                for e in eqs:
                    st.latex(e)


# ---------------------------------------------------------------- Engine Explorer: one part at a time
@st.cache_data(max_entries=8, show_spinner=False)
def altitude_rows(cfg):
    out = []
    for h in np.linspace(0, 40, 21):
        op = steady_operating_point(cfg, pa=atm_pressure(1000 * h))
        if op is not None:
            out.append(dict(h_km=float(h), isp=op["nozzle"].isp, thrust=op["nozzle"].thrust / 1e3,
                            regime=op["nozzle"].regime))
    return out


PARTS = {
    "Propellant tanks": dict(
        icon=":material/propane_tank:", role="Transient control volume", blocks={"ft", "ot"},
        what="Hold the liquid methane (or kerosene / hydrogen) and liquid oxygen. Their mass falls for as long as "
             "the valves are open; if one runs dry, the flow and the thrust collapse.",
        eqs=[r"\frac{dm_{tank}}{dt} = -\dot m - \dot m_{gg}"],
        assume=["Liquid is incompressible with constant properties.",
                "Tank (pump inlet) pressure fixed at 3 bar; no ullage-gas model.",
                "With a gas generator, its propellant also comes out of the tanks."],
        where="Full Engine Lab → Propellant & pumps tab (fuel and LOX loaded)."),
    "Pumps": dict(
        icon=":material/water_pump:", role="Steady-flow (SSSF) device", blocks={"fp", "op"},
        what="Raise each liquid from tank pressure to the discharge pressure you set. A pump's shaft power is the "
             "flow work it does on an incompressible liquid, divided by its efficiency.",
        eqs=[r"\dot W_{pump} = \frac{\dot m\,(p_{out} - p_{in})}{\rho\,\eta_p}"],
        assume=["Incompressible liquid; adiabatic; efficiency η_p is a single number.",
                "The discharge pressure is imposed (a turbine may or may not be able to supply the power)."],
        where="Full Engine Lab → Propellant & pumps tab."),
    "Valves & injector": dict(
        icon=":material/valve:", role="Steady-flow (SSSF) devices", blocks={"fv", "ov", "inj"},
        what="The mixing valves throttle each line and so set the total flow and the mixture ratio O/F. The "
             "injector orifices spray the propellants into the chamber; their pressure drop isolates the feed "
             "system from chamber pressure oscillations.",
        eqs=[r"\Delta p = \frac{\dot m^2}{2\rho\,(C_d A)^2}",
             r"p_{pump} - p_c = \frac{\dot m^2}{2\rho}\sum_i \frac{1}{(C_d A)_i^2} \;(+\,\Delta p_{jacket})"],
        assume=["Orifice flow of an incompressible liquid; valve opening scales $C_d A$ linearly.",
                "No reverse flow (check valves).",
                "Rule of thumb: injector $\\Delta p \\ge 15\\%$ of $p_c$ to avoid chugging."],
        where="Full Engine Lab → Valves tab (and Advanced tab for orifice sizes)."),
    "Cooling jacket": dict(
        icon=":material/ac_unit:", role="Steady-flow heat exchanger", blocks={"cj"},
        what="Fuel flows through narrow channels in the chamber and nozzle wall, from the nozzle exit toward the "
             "injector. It keeps the copper liner below its limit and arrives at the injector pre-heated; the heat "
             "goes back into the chamber, so cooling costs pressure drop rather than energy.",
        eqs=[r"q'' = \frac{T_{aw} - T_{cool}}{\dfrac{1}{h_g} + \dfrac{t_w}{k_w} + \dfrac{1}{h_{c,\mathrm{eff}}}}",
             r"\dot m_f\, c_p\, dT_{cool} = q''\, dA",
             r"h_g \propto \frac{p_c^{0.8}}{D_t^{0.2}}\left(\frac{A_t}{A}\right)^{0.9}"],
        assume=["Bartz gas-side coefficient (over-predicts throat flux); Dittus–Boelter coolant side with rib fins.",
                "Quasi-steady wall; constant coolant properties; no boiling.",
                "Optional film cooling lowers the effective recovery temperature near the injector."],
        where="Full Engine Lab → Cooling tab."),
    "Combustion chamber": dict(
        icon=":material/local_fire_department:", role="Transient control volume", blocks={"ch"},
        what="A storage volume where the propellants burn. It fills until the mass leaving through the nozzle "
             "equals the mass coming in, which takes a few milliseconds, and empties at shutdown.",
        eqs=[r"\frac{dm_c}{dt} = \dot m_{in} - \dot m_{noz}",
             r"\frac{dU_c}{dt} = \dot H_{in} - \dot m_{noz}\, c_p T_c",
             r"p_c = \frac{m_c R T_c}{V_c}, \qquad p_{c,\mathrm{steady}} = \frac{\dot m\, c^*}{A_t}"],
        assume=["Uniform state; negligible velocity (static = stagnation).",
                "Instant combustion to equilibrium; flame temperature, γ and M from a Cantera table vs O/F.",
                "Characteristic length L* = V_c/A_t sets the filling time and the residence time."],
        where="Full Engine Lab → Chamber & nozzle tab (L*, contraction ratio)."),
    "Nozzle": dict(
        icon=":material/air:", role="Steady-flow (SSSF) device", blocks={"noz"},
        what="Converts the hot, slow chamber gas into a fast jet. The throat chokes at Mach 1; the diverging cone "
             "accelerates the flow supersonically. How well it is matched to the outside pressure decides the "
             "regime and the Isp.",
        eqs=[r"\frac{A}{A^*} = \frac{1}{M}\left[\frac{2}{\gamma+1}\left(1 + \frac{\gamma-1}{2}M^2\right)\right]"
             r"^{\frac{\gamma+1}{2(\gamma-1)}}",
             r"F = \lambda\,\dot m\, V_e + (p_e - p_a)A_e, \qquad \lambda = \frac{1 + \cos\alpha}{2}",
             r"I_{sp} = \frac{F}{\dot m\, g_0}"],
        assume=["1-D, adiabatic, isentropic except one normal shock; quasi-steady.",
                "Flow separation (p_e < 0.4 p_a) is flagged, not modelled.", "Frozen composition."],
        where="Full Engine Lab → Chamber & nozzle tab (throat, expansion ratio, half-angle)."),
    "Turbopump": dict(
        icon=":material/settings:", role="Steady-flow (SSSF) device", blocks={"fp", "op"},
        what="A turbine on the same shaft as the pumps. A gas generator burns a little extra propellant to drive "
             "it and dumps the exhaust (costing Isp); an expander uses the fuel heated in the cooling jacket.",
        eqs=[r"\dot W_t = \eta_t\,\dot m_t\, c_p T_{in}\left[1 - PR^{-(\gamma-1)/\gamma}\right]",
             r"\eta_m \dot W_t = \dot W_{pumps}, \qquad I_{sp,sys} = \frac{F}{(\dot m + \dot m_{gg})\, g_0}"],
        assume=["Power balance only: no shaft inertia; pump pressures stay as set.",
                "Representative drive-gas properties."],
        where="Full Engine Lab → Turbopump tab."),
    "Exhaust & atmosphere": dict(
        icon=":material/public:", role="Boundary condition", blocks={"noz"},
        what="The outside pressure pushes back on the nozzle exit. Low altitude over-expands a big nozzle; high "
             "altitude under-expands a small one. A climb sweeps through both.",
        eqs=[r"p_e < p_a:\ \text{over-expanded} \qquad p_e = p_a:\ \text{ideal} \qquad p_e > p_a:\ "
             r"\text{under-expanded}",
             r"p(h) = p_b\left[1 + \frac{a\,(h - h_b)}{T_b}\right]^{-g_0/(R\,a)}"],
        assume=["U.S. Standard Atmosphere 1976 to 86 km.", "Climbs are prescribed altitude histories."],
        where="Full Engine Lab → Flight & timing tab."),
}


def _part_figure(name, res, k):
    cfg = res.config
    if name == "Propellant tanks":
        return dict((t[0], t[1]) for t in plots.engine_tabs(res))["Tanks"]
    if name == "Pumps":
        from core.flow_devices import pump_power
        fuel, ox = cfg.propellant.fuel, cfg.propellant.ox
        W = [pump_power(res.mdot_f[k], 3e5, cfg.p_fuel_supply, fuel.rho, cfg.pump_efficiency) / 1e3,
             pump_power(res.mdot_ox[k], 3e5, cfg.p_ox_supply, ox.rho, cfg.pump_efficiency) / 1e3]
        fig = go.Figure(go.Bar(x=["Fuel pump", "LOX pump"], y=W, marker_color=["#d9822b", "#4aa3df"],
                               text=[f"{v:.1f} kW" for v in W], textposition="outside"))
        fig.update_layout(title="Shaft power each pump needs", yaxis_title="Power (kW)", height=320,
                          hovermode="closest")
        return fig
    if name == "Valves & injector":
        return plots.pressure_budget(res, k)
    if name == "Cooling jacket":
        return plots.jacket_cross_section(cfg)
    if name == "Combustion chamber":
        t0 = cfg.valve_open_time
        m = res.t <= t0 + 0.15
        return plots.simple_chart(res.t[m] * 1000, [dict(y=res.p_c[m] / 1e5, name="Chamber pressure", unit="bar",
                                                        color="#2a6fdb", digits=1)],
                                  "Start-up: the chamber filling", "Pressure (bar)", x_title="Time (ms)")
    if name == "Nozzle":
        prof = nozzle_profile(res.p_c[k], res.T_c[k], res.pa[k], res.gases[k], cfg.nozzle, n=150)
        return plots.nozzle_distributions(prof)
    if name == "Turbopump":
        return plots.power_balance_history(res)
    return plots.isp_vs_altitude(altitude_rows(replace(cfg, climb=None)))


def _part_metrics(name, res, k):
    cfg = res.config
    if name == "Propellant tanks":
        return [("Fuel left", f"{res.m_ft[-1]:.1f} kg"), ("LOX left", f"{res.m_ot[-1]:.1f} kg"),
                ("Propellant used", f"{res.total_propellant():.1f} kg")]
    if name == "Pumps":
        return [("Fuel pump", f"3 → {cfg.p_fuel_supply/1e5:.0f} bar"), ("LOX pump", f"3 → {cfg.p_ox_supply/1e5:.0f} bar"),
                ("Total shaft power", f"{res.pump_power[k]/1e3:.1f} kW")]
    if name == "Valves & injector":
        return [("Mixture O/F", f"{res.of_in[k]:.2f}"), ("Injector Δp / p_c",
                                                        f"{100*min(res.dp_inj_fuel[k], res.dp_inj_ox[k])/res.p_c[k]:.0f}%"),
                ("Total flow", f"{res.mdot_in[k]:.2f} kg/s")]
    if name == "Cooling jacket":
        return [("Hottest wall", f"{res.T_wg_max[k]:.0f} K"), ("Fuel out", f"{res.T_fuel_inj[k]:.0f} K"),
                ("Heat to fuel", f"{res.Q_regen[k]/1e3:.0f} kW"), ("Jacket Δp", f"{res.dp_jacket[k]/1e5:.1f} bar")]
    if name == "Combustion chamber":
        t_s = performance.settling_time(res, res.p_c[k])
        return [("Chamber pressure", f"{res.p_c[k]/1e5:.1f} bar"), ("Gas temperature", f"{res.T_c[k]:.0f} K"),
                ("L*", f"{cfg.L_star:.2f} m"), ("Settles within 1%", f"{1000*t_s:.0f} ms" if t_s else "—")]
    if name == "Nozzle":
        return [("Regime", res.regime[k].split(" (")[0]), ("Exit Mach", f"{res.Me[k]:.2f}"),
                ("Thrust", f"{res.thrust[k]/1e3:.2f} kN"), ("Isp", f"{res.isp[k]:.0f} s")]
    if name == "Turbopump":
        gg_str = f"{res.mdot_gg[k]:.3f} kg/s" if np.isfinite(res.mdot_gg[k]) else "∞ (can't close)"
        return [("Turbine power", f"{res.turbine_power[k]/1e3:.1f} kW"), ("Pumps need", f"{res.pump_power[k]/1e3:.1f} kW"),
                ("Gas-generator flow", gg_str), ("System Isp", f"{res.isp_system[k]:.0f} s")]
    return [("Outside pressure", f"{res.pa[k]/1e5:.3f} bar"), ("Exit pressure", f"{res.pe[k]/1e5:.3f} bar"),
            ("p_e / p_a", f"{res.pe[k]/max(res.pa[k], 1.0):.2f}")]


def _pick_part(chart_key):
    """
    Clicking a part in the section view selects it (the callback runs before the page is redrawn).
    The chart then gets a new key, so it is redrawn with no leftover selection: nothing stays faded and
    clicking the same part again always works.
    """
    sel = ss.get(chart_key) or {}
    for pt in (sel.get("selection") or {}).get("points", []):
        cd = pt.get("customdata")
        cd = cd[0] if isinstance(cd, (list, tuple)) else cd
        if cd in PARTS:
            ss.exp_part = ss.exp_current = cd
            break
    ss.exp_nonce = ss.get("exp_nonce", 0) + 1


def _keep_part():
    """The part buttons cannot be emptied: re-clicking the active one keeps it selected."""
    if ss.get("exp_part") is None:
        ss.exp_part = ss.get("exp_current", list(PARTS)[0])
    else:
        ss.exp_current = ss.exp_part


def assembly_event(state, ev):
    """Apply a workbench event (place, remove, undo, reset) to an assembly: (state, ok, text), or None."""
    kind = ev.get("type")
    if kind == "place":
        return asm.place(state, str(ev.get("variant")), str(ev.get("slot")))
    if kind == "remove":
        return asm.remove(state, str(ev.get("slot")))
    if kind == "undo":
        return asm.undo(state)
    if kind == "reset":
        return asm.reset(state)
    return None


def mission_parts_build(key):
    """
    A parts mission's controls: the assembly workbench in place of sliders. Everything the parts do not set is
    fixed by the mission. Returns the engine to fly, or None while a slot is still empty.
    """
    skey = "ms_asm_" + key
    state = ss.setdefault(skey, asm.new_assembly())          # this mission's build, apart from the Explorer's
    base = mission_config(key, {})
    burn = base.valve_close_time - base.valve_open_time
    climb = f", climbing {base.climb[0] / 1e3:.0f} → {base.climb[1] / 1e3:.0f} km" if base.climb else ""
    st.caption(f":material/lock: **Fixed by this mission:** {MISSIONS[key].locked['propellant']} · "
               f"throat {base.nozzle.throat_diameter * 1e3:.0f} mm · fuel pump {base.p_fuel_supply / 1e5:.0f} bar · "
               f"LOX pump {base.p_ox_supply / 1e5:.0f} bar · {base.jacket.material} wall · {burn:.0f} s burn{climb}.")
    now = {k: s_.default for k, s_ in asm.FULL_SETTINGS.items()}
    now.update(asm.assembly_settings(state))
    data = dict(slots=state["slots"], can_undo=bool(state["history"]), changes=[],
                now={k: asm.FULL_SETTINGS[k].show(v) for k, v in now.items()},
                message=ss.pop("_msg_" + skey, None))
    ev = bridge(workbench.workbench_html(bool(ss.get("light")), mission=True), 680, key="ms_bench_" + key, data=data)
    out = assembly_event(state, ev) if ev else None
    if out:
        ss[skey], ok, text = out
        ss["_msg_" + skey] = dict(ok=ok, text=text)
        st.rerun()
    missing = asm.missing_slots(state["slots"])
    if missing:
        st.info("Fit a part to every slot to attempt the mission. Still empty: " + ", ".join(missing) + ".",
                icon=":material/build:")
        return None
    cfg = mission_config(key, asm.parts_choices(state["slots"]))
    live_preview(cfg)
    return cfg


def explorer_assembly():
    """Assembly workbench: drag parts onto slots, inspect what they change, then apply them to the lab."""
    state = ss.setdefault("assembly", asm.new_assembly())        # kept apart from the lab controls until Apply
    current = control_values("fe_", asm.FULL_SETTINGS)
    settings = asm.assembly_settings(state)
    if ss.get("asm_applied") is not None and any(
            asm.FULL_SETTINGS[k].show(current[k]) != asm.FULL_SETTINGS[k].show(v) for k, v in settings.items()):
        ss.asm_applied = None
        ss._asm_msg = None
    data = dict(slots=state["slots"], can_undo=bool(state["history"]),
                now={k: s_.show(v) for k, s_ in asm.FULL_SETTINGS.items() for v in [current[k]]},
                changes=asm.changes(settings, current),
                message=ss.pop("_asm_msg", None))           # shown once, right after the action that set it
    page = workbench.workbench_html(bool(ss.get("light")))
    ev = bridge(page, 680, key="asm_bench", data=data)
    if ev:
        kind = ev.get("type")
        out = assembly_event(state, ev)
        if out:
            state, ok, text = out
        elif kind == "apply":
            rows = asm.changes(settings, current)
            queue_inputs({"fe_" + k: v for k, v in settings.items()})
            ss.asm_applied = rows
            ok, text = True, (f"Applied to the Full Engine Lab: {len(rows)} control(s) changed." if rows
                              else "The lab already matches this assembly.")
        else:
            ok, text = False, "Unknown action."
        if kind != "apply":
            ss.asm_applied = None                         # the assembly changed after the last Apply
        ss.assembly = state
        ss._asm_msg = dict(ok=ok, text=text)
        st.rerun()
    applied = ss.get("asm_applied")
    if applied is not None:
        with st.container(border=True, key=card_key()):
            st.markdown(":material/download_done: **Applied to the Full Engine Lab.** Its controls and live preview "
                        "now use these values; every other setting is unchanged. Press **Ignite** there for a new run: "
                        "until then the lab keeps showing your previous run, marked *Previous run*.")
            if applied:
                render_table(pd.DataFrame(applied, columns=["Control", "Before", "Now"]))
            st.button("Open Full Engine Lab", icon=":material/rocket_launch:", key="asm_open", type="primary",
                      on_click=go_to, args=("Free Play · Full Engine Lab",))
    st.caption("Parts are backed by Full Engine Lab settings: each one sets a few controls (shown in the inspector) "
               "through the same limits as the sliders. Empty slots keep the lab's current setting.")


def page_explorer():
    st.header("Engine Explorer")
    st.caption("Look at the engine one part at a time: what it does, the equations the simulator solves for it, "
               "and what it is doing right now. Or build your own in the Assembly workbench.")
    view = st.radio("View", ["Inspect parts", "Assembly workbench"], horizontal=True, key="exp_view",
                    label_visibility="collapsed")
    if view == "Assembly workbench":
        ss.pop("exp_current", None)
        explorer_assembly()
        return
    names = list(PARTS)
    ss.setdefault("exp_current", names[0])
    part = st.segmented_control("Component", names, default=names[0], key="exp_part", on_change=_keep_part,
                                label_visibility="collapsed") or names[0]
    ss.exp_current = part
    res = ss.get("last_full")
    note = "your latest Full Engine Lab run"
    if res is None:
        res, note = run_full(investigations.base_cfg()), "the default engine (ignite one in the Full Engine Lab to see yours)"
    if part == "Turbopump" and not res.config.turbopump.active:
        res = run_full(replace(res.config, turbopump=Turbopump("gas_generator")))
        note += ", with a gas-generator turbopump added so there is a turbine to show"
    k = res.steady_index()
    info = PARTS[part]
    chart_key = f"exp_section_{ss.get('exp_nonce', 0)}"
    st.plotly_chart(xview.section_view(res, k, part), theme=None, key=chart_key,
                    on_select=partial(_pick_part, chart_key), selection_mode="points",
                    config={"displayModeBar": False})
    st.caption("A cut through the middle of the engine, laid out like the 3-D model. Gas is coloured by Mach number; "
               "copper = liner, blue = coolant channels, grey = closeout; ①–④ are the stations. "
               "Click any part (or use the buttons above) to explore it.")
    left, right = st.columns([5, 6], gap="large")
    with left:
        st.markdown(f"### {info['icon']} {part}")
        st.markdown(f"<span style='background:#e0f2fe;color:#0369a1;padding:3px 10px;border-radius:999px;"
                    f"font-size:.8rem;font-weight:600'>{info['role']}</span>", unsafe_allow_html=True)
        st.write(info["what"])
        with st.container(border=True, key=card_key()):
            st.plotly_chart(xview.part_diagram(part, res, k), theme=None, key="exp_diag_" + _slug(part),
                            config={"displayModeBar": False})
        st.markdown("**Governing equations**")
        for e in info["eqs"]:
            st.latex(e)
        st.markdown("**Assumptions**")
        st.markdown("\n".join(f"- {a}" for a in info["assume"]))
        st.caption(f":material/tune: Change it in: {info['where']}")
    with right:
        st.caption(f"Live values from {note}, at the steady part of the burn.")
        mets = _part_metrics(part, res, k)
        for col, (lab, val) in zip(st.columns(len(mets)), mets):
            col.metric(lab, val)
        st.plotly_chart(_part_figure(part, res, k), theme=None, key="exp_fig_" + _slug(part))


PAGES = {"Main Menu": page_menu, "Mission Mode": page_missions, "Investigations Lab": page_investigations,
         "Achievements": page_achievements, "Free Play · Full Engine Lab": page_full,
         "Free Play · Basic Lab": page_basic, "Engine Explorer": page_explorer, "Sweep Mode": page_sweep,
         "Comparison Mode": page_compare, "Validation & Benchmarks": page_validation, "Assumptions": page_assumptions}
# left rail: (section, [(page, label, Material Symbols icon)])
NAV = [("", [("Orbital Frontier", "Play Orbital Frontier", ":material/sports_esports:"),
             ("Main Menu", "Lab home", ":material/home:")]),
       ("Play", [("Mission Mode", "Mission Mode", ":material/flag:"),
                 ("Investigations Lab", "Investigations", ":material/quiz:"),
                 ("Achievements", "Achievements", ":material/workspace_premium:")]),
       ("Labs", [("Free Play · Full Engine Lab", "Full Engine Lab", ":material/rocket_launch:"),
                 ("Free Play · Basic Lab", "Basic Lab", ":material/science:"),
                 ("Engine Explorer", "Engine Explorer", ":material/view_in_ar:")]),
       ("Analyze", [("Sweep Mode", "Sweep", ":material/insights:"),
                    ("Comparison Mode", "Compare runs", ":material/compare_arrows:"),
                    ("Validation & Benchmarks", "Validation", ":material/verified:")]),
       ("Reference", [("Assumptions", "Assumptions", ":material/functions:")])]
LABEL = {page: label for _, items in NAV for page, label, _ in items}

STYLE = """
<style>
/* soften dark/light background snaps and keep top_bar opaque while pages run */
.stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"], section[data-testid="stSidebar"] {
  transition: background-color 140ms ease; }
.st-key-card_top_bar, .st-key-card_top_bar[data-stale="true"], .st-key-card_top_bar [data-stale="true"] {
  opacity: 1 !important; transition: opacity 0s !important; }
/* left rail: compact, left-aligned buttons with line icons */
section[data-testid="stSidebar"] .stButton button { justify-content: flex-start; padding: 0.35rem 0.75rem;
  border-radius: 10px; font-size: 0.93rem; }
section[data-testid="stSidebar"] .stButton { margin-bottom: -0.55rem; }
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] { letter-spacing: .12em; font-size: .7rem;
  margin-top: .9rem; }
/* the top-bar switch is the only theme control: hide Streamlit's own theme picker in menu -> Settings */
[role="dialog"] [data-testid="stSelectbox"], [role="dialog"] [data-testid="edit-theme"] { display: none !important; }
/* larger equations everywhere (Assumptions, Engine Explorer, results) */
.katex-display > .katex { font-size: 1.5em; }
.stMarkdown .katex { font-size: 1.12em; }
/* top bar numbers */
.tb-s { font-size: .8rem; color: #64748b; }
.tb-k { font-size: .68rem; letter-spacing: .14em; color: #64748b; text-transform: uppercase; }
.tb-v, [data-testid="stPopoverButton"] p { white-space: nowrap; }
.tb-v { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 1.05rem; font-weight: 700;
  color: inherit; }
</style>
"""


def _slug(page):
    return "".join(ch if ch.isalnum() else "_" for ch in page.lower())


def go_to(page):
    ss.nav = page


def nav_rail():
    ss.setdefault("nav", "Orbital Frontier")
    sb = st.sidebar
    sb.markdown("<div style='letter-spacing:.2em;font-weight:800;font-size:1.1rem'>ROCKET"
                "<span style='color:#0ea5e9'>LAB</span></div>"
                "<div style='font-size:.7rem;color:#94a3b8;letter-spacing:.1em'>AME 310 · VIRTUAL THERMO LAB</div>",
                unsafe_allow_html=True)
    for section, items in NAV:
        if section:
            sb.caption(section.upper())
        for page, label, icon in items:
            sb.button(label, icon=icon, key="nav_" + _slug(page), use_container_width=True,
                      type="primary" if ss.nav == page else "tertiary", on_click=go_to, args=(page,))


def _latest_result():
    """(result, source) of the most recently completed simulation in any mode, or (None, None)."""
    run = ss.get("latest_run")
    return (run["res"], run["source"]) if run else (None, None)


def _remove_saved(i):
    if 0 <= i < len(ss.saved_runs):
        ss.saved_runs.pop(i)


def top_bar(box):
    """Header strip on every page: last-run numbers + quick panels for saved runs, missions, quiz, achievements."""
    cleared = ss.get("cleared", {})
    got_badges = ss.get("achievements", {})
    with box:
        cols = st.columns([1.3, 0.85, 0.7, 0.85, 1.15, 1.3, 1.2, 1.25, 0.45], vertical_alignment="center")
        cols[8].button("", key="top_theme", on_click=toggle_theme,
                       icon=":material/light_mode:" if not ss.light else ":material/dark_mode:",
                       help="Switch to the light theme" if not ss.light else "Switch to the dark theme",
                       use_container_width=True)
        cols[0].markdown(f"<div class='tb-k'>Now viewing</div><div class='tb-v'>{LABEL.get(ss.nav, ss.nav)}</div>",
                         unsafe_allow_html=True)
        r, source = _latest_result()
        last = (f"<div class='tb-k' style='margin-top:.3rem'>Last run</div>"
                f"<div class='tb-s'>{html.escape(source)}</div>") if r is not None else ""
        cols[0].markdown(last, unsafe_allow_html=True)
        stats = [("Peak thrust", f"{r.thrust.max()/1e3:.2f} kN"),
                 ("Isp at peak thrust", f"{r.isp[int(np.argmax(r.thrust))]:.0f} s"),
                 ("Peak chamber p", f"{r.p_c.max()/1e5:.1f} bar")] if r is not None else [("Last run", "—"),
                                                                                           ("", ""), ("", "")]
        for col, (k_, v_) in zip(cols[1:4], stats):
            col.markdown(f"<div class='tb-k'>{k_}</div><div class='tb-v'>{v_}</div>", unsafe_allow_html=True)

        with cols[4].popover(f"Saved {len(ss.saved_runs)}", icon=":material/bookmark:", use_container_width=True):
            st.markdown("**Saved runs**")
            if not ss.saved_runs:
                st.caption("Nothing saved yet. Use *Save for comparison* under any run's results.")
            for i, (lab, run) in enumerate(ss.saved_runs):
                a, b = st.columns([5, 1], vertical_alignment="center")
                kind = "Full engine" if getattr(run, "kind", "") == "full" else "Basic lab"
                a.markdown(f"**{html.escape(str(lab))}**  \n<span style='color:#64748b;font-size:.85rem'>{kind} · "
                           f"{run.thrust.max()/1e3:.2f} kN · Isp {run.isp[int(np.argmax(run.thrust))]:.0f} s</span>",
                           unsafe_allow_html=True)
                b.button("", icon=":material/delete:", key=f"top_rm_{i}", help="Remove", on_click=_remove_saved,
                         args=(i,))
            if ss.saved_runs:
                st.button("Open Comparison", icon=":material/compare_arrows:", key="top_cmp", on_click=go_to,
                          args=("Comparison Mode",), use_container_width=True)

        with cols[5].popover(f"Missions {len(cleared)}/{len(campaign.LEVELS)}", icon=":material/flag:",
                             use_container_width=True):
            st.markdown(f"**{campaign.rank(sum(cleared.values()), len(cleared))}** · "
                        f"{sum(cleared.values()):.0f} points")
            for t in campaign.TIERS:
                lines = []
                for i, lv in enumerate(campaign.LEVELS):
                    if lv.tier != t.key:
                        continue
                    if lv.mission in cleared:
                        mark = f":material/check_circle: {lv.chapter.split(' · ')[1]} · {cleared[lv.mission]:.0f}"
                    elif campaign.unlocked(set(cleared), i, ss.get("free_levels", False)):
                        mark = f":material/play_circle: {lv.chapter.split(' · ')[1]}"
                    else:
                        mark = f":material/lock: {lv.chapter.split(' · ')[1]}"
                    lines.append(mark)
                st.markdown(f"<span style='color:{t.color};font-weight:700;font-size:.8rem'>{t.name.upper()}</span>",
                            unsafe_allow_html=True)
                st.markdown("  \n".join(lines))
            st.button("Open Mission Mode", icon=":material/flag:", key="top_missions", on_click=go_to,
                      args=("Mission Mode",), use_container_width=True)

        got, possible = quiz_totals()
        with cols[6].popover(f"Quiz {got}/{possible}", icon=":material/quiz:", use_container_width=True):
            answers = ss.get("quiz", {})
            for name, qs in _all_questions().items():
                pts = sum(q.points for q in qs if answers.get(q.qid) == q.answer)
                done = sum(q.qid in answers for q in qs)
                st.markdown(f"**{name}**  \n{pts}/{quiz.max_points(qs)} points · {done}/{len(qs)} answered")
            st.button("Open Investigations", icon=":material/quiz:", key="top_quiz", on_click=go_to,
                      args=("Investigations Lab",), use_container_width=True)

        with cols[7].popover(f"Badges {len(got_badges)}/{len(ach.ACHIEVEMENTS)}",
                             icon=":material/workspace_premium:", use_container_width=True):
            st.progress(len(got_badges) / len(ach.ACHIEVEMENTS))
            recent = sorted(got_badges, key=lambda k: got_badges[k]["when"])[-8:][::-1]
            if recent:
                for k in recent:
                    a = ach.BY_KEY[k]
                    st.markdown(f"{a.icon} **{a.title}** <span style='opacity:.72;font-size:.8rem'>· "
                                f"{got_badges[k]['where']}</span>", unsafe_allow_html=True)
            else:
                st.caption("No badges yet: run any simulation to earn your first.")
            st.button("View all achievements", icon=":material/workspace_premium:", key="top_ach", on_click=go_to,
                      args=("Achievements",), use_container_width=True)


# Light theme: the config's base theme is dark, so light mode restyles Streamlit's own widgets here. Stronger text
# contrast, shaded and outlined buttons, outlined tabs and bordered white sections on a light grey page.
LIGHT_STYLE = """
<style>
:root { --lt-bg: #eef2f6; --lt-surface: #ffffff; --lt-raised: #f7f9fc; --lt-sunken: #e3e9f0; --lt-ink: #0f172a;
  --lt-ink2: #1e293b; --lt-muted: #3f4b5e; --lt-line: #b4c0cf; --lt-strong: #8796aa; --lt-accent: #0284c7;
  --lt-accent-ink: #075985; --lt-accent-soft: #e0f2fe; --lt-shadow: 0 1px 2px rgba(15,23,42,.08),
  0 1px 3px rgba(15,23,42,.06); }
/* page, header, sidebar */
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] { background: var(--lt-bg) !important;
  color: var(--lt-ink) !important; }
[data-testid="stHeader"] { background: var(--lt-bg) !important; }
[data-testid="stToolbar"] button, [data-testid="stMainMenu"] button { color: var(--lt-ink2) !important; }
section[data-testid="stSidebar"], [data-testid="stSidebarContent"] { background: #e6ebf2 !important;
  border-right: 1px solid var(--lt-line) !important; }
/* text */
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6, .stApp p, .stApp li, .stApp label,
.stApp span, .stApp summary, [data-testid="stMarkdownContainer"], [data-testid="stWidgetLabel"] {
  color: var(--lt-ink); }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p, .stApp small {
  color: var(--lt-muted) !important; }
.stApp a { color: var(--lt-accent-ink) !important; }
.stApp code { background: var(--lt-sunken) !important; color: #9a3412 !important; }
.stApp hr { border-color: var(--lt-line) !important; }
.tb-k, .tb-s { color: var(--lt-muted) !important; }
/* sections: bordered containers and expanders become white cards */
.stApp [class*="st-key-card_"], [data-testid="stExpander"] details {
  background: var(--lt-surface) !important; border: 1.5px solid var(--lt-line) !important;
  border-radius: 12px !important; box-shadow: var(--lt-shadow) !important; }
.stApp [data-testid="stVerticalBlock"] { border-color: var(--lt-line) !important; }   /* any other border */
[data-testid="stExpander"] summary { background: var(--lt-raised) !important; border-radius: 11px 11px 0 0;
  border-bottom: 1px solid var(--lt-line) !important; }
[data-testid="stExpander"] details:not([open]) summary { border-bottom: none !important; border-radius: 11px; }
[data-testid="stExpander"] summary:hover { background: var(--lt-sunken) !important; }
/* buttons: shaded, outlined, clearly raised (include portaled popovers, which live outside .stApp) */
.stApp button[kind="secondary"], .stApp [data-testid="stBaseButton-secondary"],
.stApp [data-testid="stPopoverButton"], .stApp [data-testid="stBaseButton-secondaryFormSubmit"],
[data-testid="stDownloadButton"] button, [data-testid="stPopoverBody"] button[kind="secondary"],
[data-testid="stPopoverBody"] [data-testid="stBaseButton-secondary"] {
  background: linear-gradient(#ffffff, #eef2f7) !important; color: var(--lt-ink) !important;
  border: 1.5px solid var(--lt-strong) !important; box-shadow: var(--lt-shadow) !important; }
.stApp button[kind="secondary"]:hover, .stApp [data-testid="stBaseButton-secondary"]:hover,
.stApp [data-testid="stPopoverButton"]:hover, [data-testid="stDownloadButton"] button:hover,
[data-testid="stPopoverBody"] button[kind="secondary"]:hover,
[data-testid="stPopoverBody"] [data-testid="stBaseButton-secondary"]:hover {
  background: linear-gradient(#f8fbff, #e1ecf7) !important; border-color: var(--lt-accent) !important;
  color: var(--lt-accent-ink) !important; }
[data-testid="stPopoverBody"] button[kind="secondary"]:hover *,
[data-testid="stPopoverBody"] [data-testid="stBaseButton-secondary"]:hover * { color: var(--lt-accent-ink) !important; }
.stApp button[kind="primary"], .stApp [data-testid="stBaseButton-primary"],
[data-testid="stPopoverBody"] button[kind="primary"],
[data-testid="stPopoverBody"] [data-testid="stBaseButton-primary"] {
  background: linear-gradient(#0ea5e9, #0284c7) !important; color: #ffffff !important;
  border: 1.5px solid #0369a1 !important; box-shadow: 0 1px 3px rgba(2,132,199,.35) !important; }
.stApp button[kind="primary"] *, .stApp [data-testid="stBaseButton-primary"] *,
[data-testid="stPopoverBody"] button[kind="primary"] *,
[data-testid="stPopoverBody"] [data-testid="stBaseButton-primary"] * { color: #ffffff !important; }
.stApp button[kind="primary"]:hover,
[data-testid="stPopoverBody"] button[kind="primary"]:hover { background: linear-gradient(#0284c7, #0369a1) !important; }
.stApp button:disabled, [data-testid="stPopoverBody"] button:disabled { background: var(--lt-sunken) !important;
  color: #7b8798 !important; border-color: var(--lt-line) !important; box-shadow: none !important; }
section[data-testid="stSidebar"] button[kind="tertiary"], section[data-testid="stSidebar"]
[data-testid="stBaseButton-tertiary"] { color: var(--lt-ink2) !important; border: 1px solid transparent !important; }
section[data-testid="stSidebar"] button[kind="tertiary"]:hover,
section[data-testid="stSidebar"] [data-testid="stBaseButton-tertiary"]:hover {
  background: #ffffff !important; border-color: var(--lt-line) !important; color: var(--lt-accent-ink) !important; }
/* tabs: an outlined tab strip; the open tab is white and joined to its panel */
.stApp [data-baseweb="tab-list"] { gap: 4px; border-bottom: 1.5px solid var(--lt-strong) !important; }
.stApp [data-baseweb="tab-border"] { display: none !important; }
.stApp [data-baseweb="tab-highlight"] { background: var(--lt-accent) !important; height: 3px !important; }
.stApp button[data-baseweb="tab"] { background: var(--lt-sunken) !important; border: 1.5px solid var(--lt-line)
  !important; border-bottom: none !important; border-radius: 8px 8px 0 0 !important; padding: 6px 14px !important;
  margin-bottom: -1.5px; }
.stApp button[data-baseweb="tab"] p, .stApp button[data-baseweb="tab"] span { color: var(--lt-muted) !important; }
.stApp button[data-baseweb="tab"]:hover { background: #edf2f8 !important; }
.stApp button[data-baseweb="tab"][aria-selected="true"] { background: var(--lt-surface) !important;
  border-color: var(--lt-strong) !important; }
.stApp button[data-baseweb="tab"][aria-selected="true"] p,
.stApp button[data-baseweb="tab"][aria-selected="true"] span { color: var(--lt-accent-ink) !important;
  font-weight: 600; }
/* inputs, selects, dropdown menus, popovers, tooltips */
.stApp [data-baseweb="select"] > div, .stApp [data-baseweb="input"], .stApp [data-baseweb="base-input"],
.stApp [data-baseweb="textarea"], .stApp input, .stApp textarea { background: var(--lt-surface) !important;
  color: var(--lt-ink) !important; border-color: var(--lt-strong) !important; }
.stApp [data-baseweb="select"] svg { color: var(--lt-ink2) !important; }
[data-baseweb="popover"], [data-testid="stPopoverBody"] { background: var(--lt-surface) !important;
  color: var(--lt-ink) !important; border: 1px solid var(--lt-line) !important; border-radius: 12px !important;
  box-shadow: 0 8px 24px rgba(15,23,42,.12), 0 2px 6px rgba(15,23,42,.08) !important; }
[data-baseweb="popover"] > div, [data-baseweb="popover"] ul, [data-baseweb="menu"] {
  background: transparent !important; color: var(--lt-ink) !important; border: none !important;
  box-shadow: none !important; }
[data-baseweb="popover"] li, [data-baseweb="popover"] li *, [data-testid="stPopoverBody"] * { color: var(--lt-ink); }
[data-baseweb="popover"] li:hover, [data-baseweb="popover"] li[aria-selected="true"] {
  background: var(--lt-accent-soft) !important; }
[data-testid="stTooltipContent"] { background: #1e293b !important; color: #f8fafc !important; }
[data-testid="stTooltipContent"] * { color: #f8fafc !important; }
.stApp [data-baseweb="tag"] { background: var(--lt-accent-soft) !important; border: 1px solid #7dd3fc !important; }
.stApp [data-baseweb="tag"] span { color: var(--lt-accent-ink) !important; }
/* sliders, radios, checkboxes, toggles */
.stApp [data-testid="stSlider"] [data-baseweb="slider"] > div > div:first-child { background: #c3ccd8; }
.stApp [data-testid="stSliderTickBarMin"], .stApp [data-testid="stSliderTickBarMax"] {
  color: var(--lt-muted) !important; }
.stApp label[data-baseweb="radio"]:has(input:not(:checked)) > div:first-child {
  background: var(--lt-strong) !important; }
.stApp label[data-baseweb="radio"]:has(input:not(:checked)) > div:first-child > div {
  background: #ffffff !important; }
.stApp label[data-baseweb="checkbox"]:has(input:not(:checked)) > span:first-child {
  background: #ffffff !important; border-color: var(--lt-strong) !important; }
/* segmented controls (Engine Explorer parts) */
.stApp [data-testid="stBaseButton-segmented_control"] { background: linear-gradient(#ffffff, #eef2f7) !important;
  color: var(--lt-ink2) !important; border-color: var(--lt-strong) !important; }
.stApp [data-testid="stBaseButton-segmented_control"]:hover { background: var(--lt-accent-soft) !important;
  color: var(--lt-accent-ink) !important; }
.stApp [data-testid="stBaseButton-segmented_controlActive"] { background: var(--lt-accent-soft) !important;
  color: var(--lt-accent-ink) !important; border-color: var(--lt-accent) !important; font-weight: 600; }
.stApp [data-testid="stBaseButton-segmented_control"] *, .stApp [data-testid="stBaseButton-segmented_controlActive"] * {
  color: inherit !important; }
/* progress bars: a visible light track */
.stApp [data-testid="stProgress"] [role="progressbar"] > div > div,
[data-testid="stPopoverBody"] [data-testid="stProgress"] [role="progressbar"] > div > div {
  background-color: #d5dde7 !important; }
/* metrics, alerts, chat bubbles, toasts */
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] p { color: var(--lt-muted) !important; }
[data-testid="stMetricValue"] { color: var(--lt-ink) !important; }
/* delta chips carry the dark theme's pale green / red / grey: darken the text, keep the hue and the light tint */
[data-testid="stMetricDelta"] > * { filter: brightness(.5) saturate(1.6); }
[data-testid="stAlertContainer"] { border: 1px solid rgba(15,23,42,.14) !important; }
[data-testid="stAlertContentInfo"], [data-testid="stAlertContentInfo"] * { color: #0c4a6e !important; }
[data-testid="stAlertContentSuccess"], [data-testid="stAlertContentSuccess"] * { color: #14532d !important; }
[data-testid="stAlertContentWarning"], [data-testid="stAlertContentWarning"] * { color: #713f12 !important; }
[data-testid="stAlertContentError"], [data-testid="stAlertContentError"] * { color: #7f1d1d !important; }
[data-testid="stChatMessage"] { background: var(--lt-surface) !important; border: 1px solid var(--lt-line)
  !important; box-shadow: var(--lt-shadow); }
[data-testid="stToast"] { background: var(--lt-surface) !important; color: var(--lt-ink) !important;
  border: 1px solid var(--lt-line) !important; }
/* charts carry their own paper_bgcolor; draw only the light-mode card border here to avoid flashes */
.stApp [data-testid="stPlotlyChart"] { border: 1px solid #d3dbe5; border-radius: 10px;
  overflow: hidden; }
</style>
"""

restore_lab_settings()
apply_pending_inputs()
if ss.get("nav", "Orbital Frontier") == "Orbital Frontier":
    # Keep the lab navigation mounted across mode switches, but give the game the entire viewport.
    nav_rail()
    st.markdown("""
    <style>
    [data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
    [data-testid="collapsedControl"], [data-testid="stToolbar"] {display:none !important}
    [data-testid="stMainBlockContainer"], .block-container {padding:0 !important; max-width:none !important}
    [data-testid="stMain"] {overflow:hidden !important; background:#051126}
    iframe[title*="orbital_frontier"] {position:fixed; inset:0; width:100% !important; height:100dvh !important;
        z-index:100; border:0}
    </style>
    """, unsafe_allow_html=True)
    previous = ss.get("_stand_result", {})
    event = _game_component(key="orbital_game", stand=previous, ratings=launch_ratings(), catalog=CATALOG)
    if event == "lab":
        go_to("Main Menu")
        st.rerun()
    if isinstance(event, dict) and event.get("type") == "fire" and event.get("id") != previous.get("id"):
        try:
            response = fire_engine(event.get("settings"))
        except (ValueError, TypeError, ArithmeticError, RuntimeError):
            response = {"error": "The solver could not finish this burn. Reset the controls and try again."}
        ss["_stand_result"] = dict(response, id=event.get("id"))
        st.rerun()
    keep_lab_settings()
    st.stop()

st.markdown(LIGHT_STYLE if ss.light else "", unsafe_allow_html=True)
plots.set_theme(not ss.light)       # charts, tables and diagrams follow the top-bar theme switch
nav_rail()
with st.sidebar:
    st.markdown(STYLE, unsafe_allow_html=True)
    components.html(THEME_GUARD, height=0)
# Persistent container (not st.empty) keeps the top bar mounted in place while the page below runs.
top = st.container(border=True, key="card_top_bar")
PAGES[ss.nav]()
check_progress_achievements()
top_bar(top)
announce_new_badges()
keep_lab_settings()
