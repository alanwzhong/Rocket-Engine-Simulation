"""Plotly figures: time histories, nozzle axial distributions, comparison overlays."""
from __future__ import annotations

import math

import numpy as np
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

from core.cooling import CoolingJacket
from core.nozzle import solve_nozzle
from core.performance import jet_power, propellant_used
from core.turbopump import delivered_power

COLORS = ["#2a6fdb", "#e4572e", "#17a398", "#f3a712", "#8e44ad"]
NEUTRAL_LINE = "#94a3b8"
SECONDARY_BAR = "#64748b"


# --------------------------------------------------------------------------------------------
# One friendly look for every chart: large readable text, light grid, a single hover box that
# shows every curve's value at once, legend on top. (The app passes theme=None to Streamlit so
# this template is used instead of Streamlit's own chart theme.)
# --------------------------------------------------------------------------------------------
FONT = "Inter, Segoe UI, Helvetica Neue, Arial, sans-serif"


def _template(dark):
    ink, sub, grid, line, bg = (("#e2e8f0", "#cbd5e1", "#262c38", "#3b4252", "#0e1117") if dark else
                                ("#1e293b", "#334155", "#e9edf2", "#b8c2cc", "white"))
    axis = dict(showgrid=True, gridcolor=grid, zeroline=False, linecolor=line, ticks="outside", tickcolor=line,
                title=dict(font=dict(size=14, color=sub)), automargin=True)
    return go.layout.Template(layout=dict(
        font=dict(family=FONT, size=14, color=ink),
        title=dict(font=dict(size=17, color=ink), x=0.0, xanchor="left", y=0.97, yanchor="top"),
        colorway=COLORS, paper_bgcolor=bg, plot_bgcolor=bg, xaxis=axis, yaxis=axis,
        hovermode="x unified", hoverlabel=dict(bgcolor="#0f172a" if dark else "white", font=dict(size=13)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0.0, bgcolor="rgba(0,0,0,0)",
                    font=dict(size=12.5)),
        margin=dict(l=60, r=30, t=82, b=50)))


pio.templates["lab"] = _template(False)
pio.templates["lab_dark"] = _template(True)
pio.templates.default = "plotly_white+lab"
DARK = False


def set_theme(dark: bool):
    """Match the charts to Streamlit's light or dark theme (called by the app on every run)."""
    global DARK
    DARK = bool(dark)
    pio.templates.default = "plotly_dark+lab_dark" if DARK else "plotly_white+lab"


def _ann_bg():
    return "rgba(14,17,23,0.85)" if DARK else "rgba(255,255,255,0.85)"


def _label(s: str) -> str:
    """Turn a trailing ' [unit]' in a data-key string into ' (unit)' for UI display."""
    if s.endswith("]") and " [" in s:
        head, unit = s.rsplit(" [", 1)
        return f"{head} ({unit[:-1]})"
    return s


def _split_unit(s: str) -> tuple[str, str]:
    """Return (name, unit) from a metric string like 'Isp [s]'."""
    if s.endswith("]") and " [" in s:
        head, unit = s.rsplit(" [", 1)
        return head, unit[:-1]
    return s, ""


def _digits_for(unit: str) -> int:
    if unit in ("K", "s"):
        return 0
    if unit in ("bar", "kW"):
        return 1
    return 2


def _inside_legend():
    return dict(orientation="v", x=0.99, y=0.99, xanchor="right", yanchor="top", bgcolor=_ann_bg(),
                bordercolor="rgba(148,163,184,0.28)", borderwidth=1, font=dict(size=12))


def simple_chart(x, series, title, y_title, x_title="Time (s)", height=360, hlines=(), y_range=None,
                 vlines=()):
    """
    One clean line chart: `series` is a list of dicts with keys y, name, and optional x, color, dash, unit, digits.
    `hlines`/`vlines`: (value, label, color) reference lines with plain-language labels.
    """
    fig = go.Figure()
    for s in series:
        unit = s.get("unit", "")
        suffix = f" {unit}" if unit else ""
        digits = s.get("digits", 2)
        fig.add_trace(go.Scatter(
            x=x if s.get("x") is None else s["x"], y=s["y"], name=s["name"], mode="lines",
            line=dict(color=s.get("color"), dash=s.get("dash", "solid"), width=s.get("width", 3)),
            hovertemplate=f"%{{y:.{digits}f}}{suffix}<extra>{s['name']}</extra>"))
    for v, label, color in hlines:
        fig.add_hline(y=v, line=dict(color=color, dash="dash", width=2), annotation_text=label,
                      annotation_position="top left", annotation_font=dict(color=color, size=13))
    for v, label, color in vlines:
        fig.add_vline(x=v, line=dict(color=color, dash="dot", width=2), annotation_text=label,
                      annotation_position="top right", annotation_font=dict(color=color, size=12))
    fig.update_layout(title=title, height=height, xaxis_title=x_title, yaxis_title=y_title,
                      showlegend=len(series) > 1)
    if y_range:
        fig.update_yaxes(range=y_range)
    return fig


# --------------------------------------------------------------------------------------------
# Playback: reveal every curve progressively along its x axis (time, or the swept input)
# --------------------------------------------------------------------------------------------
PLAY_POINTS = 110   # max points per curve inside the animation frames (the still chart keeps every point)
PLAY_SPEEDS = (0.1, 0.25, 0.5, 1.0, 2.0)   # time charts: 1 = real time; sweeps: 1 = SWEEP_POINT_MS per point
SWEEP_POINT_MS = 300
MIN_FRAME_MS = 20   # browsers cannot draw frames much faster than this


def _shape_points(x, y, n):
    """
    Indices of about n points that keep a curve's shape: spaced evenly along its length on the (normalised) chart,
    so a fast start-up or shutdown keeps its detail while flat stretches need only a few points.
    """
    if len(x) <= n:
        return np.arange(len(x))
    yy = np.where(np.isfinite(y), y, np.nanmean(y) if np.isfinite(y).any() else 0.0)
    sx = (np.nanmax(x) - np.nanmin(x)) or 1.0
    sy = (np.nanmax(yy) - np.nanmin(yy)) or 1.0
    seg = np.hypot(np.diff(x) / sx, np.diff(yy) / sy) + 0.25 / len(x)   # small floor keeps some points in time
    s = np.r_[0.0, np.cumsum(seg)]
    idx = np.searchsorted(s, np.linspace(0.0, s[-1], n))
    return np.unique(np.r_[0, idx.clip(0, len(x) - 1), len(x) - 1])


def _axis_key(ref, letter):
    """'x2' -> 'xaxis2' (layout key of a trace's axis)."""
    return f"{letter}axis{(ref or letter)[1:]}"


def _horizontal_limits(fig, axis):
    return [s.y0 for s in fig.layout.shapes
            if s.type == "line" and s.yref == axis and s.y0 == s.y1 and isinstance(s.y0, (int, float))
            and math.isfinite(s.y0)]


def add_playback(fig, values=None, n_frames=None, frame_ms=None, speed=1.0, prefix="t = ", fmt="{:.2f} s"):
    """
    Add Play / Resume / Pause buttons and a slider that draw the curves up to a moving x.

    Timing: `frame_ms` per frame if given (divided by `speed`); otherwise real time on the x axis (seconds)
    divided by `speed`, so speed 1 plays a 2.75 s burn in 2.75 s and 0.25 in 11 s.

    Every scatter trace with more than two points is animated; short traces (reference lines) stay as they are.
    `values`: the x positions of the frames (default: `n_frames` evenly spaced over the data). The figure opens
    at the last frame, so before anyone presses Play it looks exactly like the still chart.
    """
    anim = [i for i, tr in enumerate(fig.data)
            if tr.type == "scatter" and tr.x is not None and tr.y is not None and len(tr.x) > 2]
    if not anim:
        return fig
    data = {}
    for i in anim:
        x = np.asarray(fig.data[i].x, dtype=float)
        y = np.asarray([np.nan if v is None else v for v in fig.data[i].y], dtype=float)
        keep = _shape_points(x, y, PLAY_POINTS)
        data[i] = (x[keep].astype(np.float32), y[keep].astype(np.float32))   # float32 halves the payload
    x_all = np.concatenate([d[0] for d in data.values()])
    x_lo, x_hi = float(np.nanmin(x_all)), float(np.nanmax(x_all))
    speed = max(float(speed or 1.0), 1e-3)
    if values is None:
        if n_frames is None:                         # about one frame every 60 ms of playback, 40 to 120 frames
            n_frames = int(np.clip((x_hi - x_lo) * 1000.0 / speed / 60.0, 40, 120))
        values = np.linspace(x_lo, x_hi, n_frames)
    else:
        values = np.asarray(sorted(set(values)), float)

    # fixed axis ranges, or the axes would rescale as the curves grow; one time cursor per subplot
    pairs = {}
    for i in anim:
        pairs.setdefault((fig.data[i].xaxis or "x", fig.data[i].yaxis or "y"), []).append(i)
    cursors = []
    for (xa, ya), idx in pairs.items():
        xl, yl = fig.layout[_axis_key(xa, "x")], fig.layout[_axis_key(ya, "y")]
        if xl.range is None:
            xs = np.concatenate([data[i][0] for i in idx])
            lo, hi = float(np.nanmin(xs)), float(np.nanmax(xs))
            pad = 0.02 * (hi - lo) if any("markers" in (fig.data[i].mode or "") for i in idx) else 0.0
            xl.range = [lo - pad, hi + pad]
        if yl.range is None:
            ys = np.concatenate([*(data[i][1] for i in idx), _horizontal_limits(fig, ya)])
            ys = ys[np.isfinite(ys)]
            if yl.type == "log":
                ys = ys[ys > 0]
                if len(ys):
                    lo_e, hi_e = math.log10(float(ys.min())), math.log10(float(ys.max()))
                    pad = (hi_e - lo_e) or 1.0
                    yl.range = [lo_e - 0.06 * pad, hi_e + 0.1 * pad]
                else:
                    yl.range = [0.0, 1.0]
                cursor_yr = [10.0 ** yl.range[0], 10.0 ** yl.range[1]]
            else:
                lo, hi = (float(ys.min()), float(ys.max())) if len(ys) else (0.0, 1.0)
                pad = (hi - lo) or max(abs(hi), 1.0)
                yl.range = [lo - 0.06 * pad, hi + 0.1 * pad]
                cursor_yr = list(yl.range)
        else:
            cursor_yr = ([10.0 ** yl.range[0], 10.0 ** yl.range[1]]
                         if yl.type == "log" else list(yl.range))
        fig.add_trace(go.Scatter(x=[x_hi, x_hi], y=cursor_yr, mode="lines", xaxis=xa, yaxis=ya,
                                 line=dict(color=NEUTRAL_LINE, width=1.5, dash="dot"), hoverinfo="skip",
                                 showlegend=False, name="time cursor"))
        cursors.append((len(fig.data) - 1, cursor_yr))

    frames = []
    for k, v in enumerate(values):
        if k == len(values) - 1:            # the last frame restores every point, exactly like the still chart
            traces = [go.Scatter(x=fig.data[i].x, y=fig.data[i].y) for i in anim]
        else:
            tol = 1e-6 * max(1.0, abs(v))                  # float32 rounding must not drop the point at v
            traces = [go.Scatter(x=data[i][0][data[i][0] <= v + tol], y=data[i][1][data[i][0] <= v + tol])
                      for i in anim]
        traces += [go.Scatter(x=[v, v], y=yr) for _, yr in cursors]
        frames.append(go.Frame(data=traces, traces=anim + [c for c, _ in cursors], name=str(k)))
    fig.frames = frames
    still = dict(mode="immediate", frame=dict(duration=0, redraw=False), transition=dict(duration=0))
    if frame_ms is None:
        frame_ms = (x_hi - x_lo) * 1000.0 / max(len(values) - 1, 1)
    frame_ms = max(MIN_FRAME_MS, frame_ms / speed)
    run = dict(frame=dict(duration=frame_ms, redraw=False), transition=dict(duration=0))
    names = [f.name for f in frames]
    fig.update_layout(
        updatemenus=[dict(type="buttons", direction="left", showactive=False, x=0.0, y=0.0, xanchor="left",
                          yanchor="top", pad=dict(t=74, r=10), font=dict(size=13),
                          buttons=[dict(label="▶ Play", method="animate",
                                        args=[names, dict(run, mode="immediate", fromcurrent=False)]),
                                   dict(label="⏵ Resume", method="animate",
                                        args=[None, dict(run, mode="immediate", fromcurrent=True)]),
                                   dict(label="❚❚ Pause", method="animate", args=[[None], still])])],
        sliders=[dict(active=len(frames) - 1, x=0.36, len=0.64, y=0.0, yanchor="top", pad=dict(t=64, b=0),
                      currentvalue=dict(prefix=prefix, xanchor="right",
                                        font=dict(size=14, color="#e2e8f0" if DARK else "#1e293b")),
                      font=dict(size=11, color="rgba(0,0,0,0)"), ticklen=0,   # labels only in currentvalue
                      steps=[dict(method="animate", label=fmt.format(v), args=[[f.name], still])
                             for v, f in zip(values, frames)])],
        height=(fig.layout.height or 360) + 95,
        margin=dict(b=(fig.layout.margin.b or 50) + 95))
    return fig


def _burn_window(r):
    """Shaded 'valves open' band for time charts."""
    c = r.config
    return c.valve_open_time, c.valve_close_time


def _shade_burn(fig, r):
    t0, t1 = _burn_window(r)
    fig.add_vrect(x0=t0, x1=t1, fillcolor="#2a6fdb", opacity=0.05, line_width=0,
                  annotation_text="valves open", annotation_position="top left",
                  annotation_font=dict(size=12, color=NEUTRAL_LINE))
    if fig.layout.yaxis.range is None:
        ys = [float(y) for tr in fig.data if getattr(tr, "y", None) is not None
              for y in tr.y if y is not None and math.isfinite(float(y))]
        ys.extend(_horizontal_limits(fig, "y"))
        if ys:
            lo, hi = min(ys), max(ys)
            span = (hi - lo) or max(abs(hi), 1.0)
            fig.update_yaxes(range=[lo - 0.05 * span, hi + 0.14 * span])
    return fig


def engine_tabs(r):
    """Full Engine time history as separate, single-topic charts: [(tab label, figure, what-to-look-for)]."""
    c = r.config
    t = r.t
    burn = r.mdot_out > 0
    isp_series = [dict(y=r.isp[burn], name="Isp", color=COLORS[0], unit="s", digits=0)]
    if c.turbopump.cycle == "gas_generator":
        isp_series.append(dict(y=r.isp_system[burn], name="System Isp (incl. gas generator)",
                               color=COLORS[4], dash="dash", unit="s", digits=0))
    tabs = [
        ("Chamber pressure",
         simple_chart(t, [dict(y=r.p_c / 1e5, name="Chamber pressure", color=COLORS[0], unit="bar", digits=1)],
                      "Chamber pressure over the run", "Pressure (bar)"),
         "The chamber fills in a few milliseconds after the valves open, holds a steady level, then empties at "
         "shutdown. That fill-hold-empty shape is the transient part of the engine."),
        ("Thrust",
         simple_chart(t, [dict(y=r.thrust / 1e3, name="Thrust", color=COLORS[1], unit="kN", digits=2)],
                      "Thrust over the run", "Thrust (kN)"),
         "Thrust follows chamber pressure closely: F ≈ C_F · p_c · A_t."),
        ("Efficiency (Isp)",
         simple_chart(t[burn], isp_series, "Specific impulse over the burn", "Isp (s)"),
         "Higher Isp = more thrust from every kilogram of propellant. It rises during a climb as the air thins."),
        ("Propellant flow",
         simple_chart(t, [dict(y=r.mdot_f, name="Fuel", color="#d9822b", unit="kg/s", digits=2),
                          dict(y=r.mdot_ox, name="Liquid oxygen", color="#4aa3df", unit="kg/s", digits=2),
                          dict(y=r.mdot_out, name="Out through the nozzle", color=NEUTRAL_LINE,
                               dash="dot", unit="kg/s", digits=2)],
                      "How fast propellant flows", "Mass flow (kg/s)"),
         "At steady state, mass in = mass out. During start-up more goes in than out: that difference is the "
         "chamber filling up."),
        ("Mixture ratio",
         simple_chart(t, [dict(y=r.of_in, name="Injected O/F", color=COLORS[2], digits=2),
                          dict(y=r.of_c, name="In the chamber", color=COLORS[2], dash="dot", digits=2)],
                      "Oxygen-to-fuel mixture ratio", "O/F (kg oxygen per kg fuel)"),
         "The mixture sets the flame temperature and the exhaust's molecular weight, and so the Isp."),
        ("Temperatures",
         simple_chart(t, [dict(y=r.T_c, name="Chamber gas", color=COLORS[1], unit="K", digits=0),
                          dict(y=r.T_wg_max, name="Hottest wall", color="#8e44ad", unit="K", digits=0),
                          dict(y=r.T_fuel_inj, name="Fuel at injector", color="#d9822b", unit="K", digits=0)],
                      "Gas, wall and fuel temperatures", "Temperature (K)",
                      hlines=[(c.jacket.T_wall_limit, f"wall limit {c.jacket.T_wall_limit:.0f} K", "#8e44ad")]),
         "The gas is over 3000 K but the cooled wall stays far cooler: the fuel in the jacket carries the heat away."),
        ("Tanks",
         simple_chart(t, [dict(y=r.m_ft, name="Fuel tank", color="#d9822b", unit="kg", digits=1),
                          dict(y=r.m_ot, name="Oxygen tank", color="#4aa3df", unit="kg", digits=1)],
                      "Propellant left in the tanks", "Mass (kg)"),
         "The tanks are transient control volumes: they drain for as long as the valves are open."),
    ]
    for _, fig, _ in tabs:
        _shade_burn(fig, r)
    return tabs


def basic_tabs(r):
    """Basic Lab time history as single-topic charts: [(tab label, figure, what-to-look-for)]."""
    t = r.t
    burn = r.mdot_out > 0
    tabs = [
        ("Chamber pressure",
         simple_chart(t, [dict(y=r.p_c / 1e5, name="Chamber pressure", color=COLORS[0], unit="bar", digits=1)],
                      "Chamber pressure over the run", "Pressure (bar)"),
         "The chamber is a storage volume: it fills until mass out through the nozzle equals mass in."),
        ("Thrust",
         simple_chart(t, [dict(y=r.thrust / 1e3, name="Thrust", color=COLORS[1], unit="kN", digits=2)],
                      "Thrust over the run", "Thrust (kN)"),
         "Thrust tracks chamber pressure."),
        ("Efficiency (Isp)",
         simple_chart(t[burn], [dict(y=r.isp[burn], name="Isp", color=COLORS[0], unit="s", digits=0)],
                      "Specific impulse over the burn", "Isp (s)"),
         "Isp depends mostly on the gas (temperature and molecular weight) and on how well the nozzle is matched "
         "to the outside pressure."),
        ("Mass flow",
         simple_chart(t, [dict(y=r.mdot_in, name="Into the chamber", color=COLORS[2], unit="kg/s", digits=2),
                          dict(y=r.mdot_out, name="Out through the nozzle", color=NEUTRAL_LINE, dash="dot",
                               unit="kg/s", digits=2)],
                      "Mass flowing in and out", "Mass flow (kg/s)"),
         "Where the two lines differ, the chamber is filling (in > out) or emptying (out > in)."),
        ("Chamber temperature",
         simple_chart(t, [dict(y=r.T_c, name="Chamber gas", color=COLORS[1], unit="K", digits=0)],
                      "Chamber gas temperature", "Temperature (K)"),
         "In a blowdown the tank gas cools as it expands, so the chamber temperature drifts down too."),
    ]
    if r.config.feed_mode == "blowdown":
        tabs.append((
            "Tank",
            simple_chart(t, [dict(y=r.p_t / 1e5, name="Tank pressure", color=COLORS[4], unit="bar", digits=1)],
                         "Gas tank pressure", "Pressure (bar)"),
            "A blowdown tank has no steady state: its pressure falls for the whole burn."))
    for _, fig, _ in tabs:
        _shade_burn(fig, r)
    return tabs


def comparison_tabs(results, labels):
    """Comparison Mode: single-topic overlay charts [(tab label, figure, what-to-look-for)]."""
    specs = [
        ("Chamber pressure", "Chamber pressure over the run", "Pressure (bar)", "bar", 1,
         lambda r: r.p_c / 1e5,
         "Compare peak pressure, how fast each engine fills, and when shutdown begins."),
        ("Chamber temperature", "Chamber gas temperature over the run", "Temperature (K)", "K", 0,
         lambda r: r.T_c,
         "Mixture ratio and wall cooling decide gas temperature; blowdown tanks cool during expansion."),
        ("Gas mass", "Gas mass stored in the chamber", "Gas mass (g)", "g", 1,
         lambda r: r.m_c * 1000,
         "Stored chamber mass scales with pressure and chamber volume."),
        ("Propellant used", "Cumulative propellant used", "Propellant used (kg)", "kg", 2,
         propellant_used,
         "Includes main chamber feed plus any gas-generator flow dumped overboard."),
        ("Thrust", "Thrust over the run", "Thrust (kN)", "kN", 2,
         lambda r: r.thrust / 1e3,
         "Area under the thrust curve equals total impulse."),
        ("Jet power", "Jet kinetic power over the run", "Jet power (MW)", "MW", 2,
         lambda r: jet_power(r) / 1e6,
         "Rate of useful kinetic work leaving the nozzle exit."),
    ]
    tabs = []
    for tab_label, title, y_title, unit, digits, getter, look in specs:
        series = [dict(x=r.t, y=getter(r), name=lab, color=COLORS[i % len(COLORS)], unit=unit, digits=digits)
                  for i, (r, lab) in enumerate(zip(results, labels))]
        tabs.append((tab_label, simple_chart(None, series, title, y_title), look))
    return tabs


def energy_comparison(rows, labels):
    """Comparison Mode: where the energy went over each whole run (grouped bars, one colour per run)."""
    items = [("Enthalpy into nozzle", "Enthalpy into nozzle [MJ]"),
             ("Jet kinetic energy (work output)", "Jet kinetic energy (work output) [MJ]"),
             ("Pump work in", "Pump work [MJ]"),
             ("Heat recycled by jacket", "Heat recycled by cooling jacket [MJ]")]
    cats = [n for n, _ in items]
    fig = go.Figure()
    n_runs = max(len(rows), 1)
    max_val = 0.0
    for i, (row, lab) in enumerate(zip(rows, labels)):
        raw = [row.get(key) for _, key in items]
        vals = [None if (v is None or not math.isfinite(float(v))) else float(v) for v in raw]
        finite_vals = [v for v in vals if v is not None]
        if finite_vals:
            max_val = max(max_val, max(finite_vals))
        fig.add_trace(go.Bar(
            name=lab, x=cats, y=vals, marker_color=COLORS[i % len(COLORS)],
            text=["" if v is None else f"{v:.2f} MJ" for v in vals], textposition="outside", cliponaxis=False,
            hovertemplate=f"%{{x}}: %{{y:.2f}} MJ<extra>{lab}</extra>"))
        delta = ((i + 0.5) / n_runs - 0.5) * 0.8 if n_runs > 1 else 0.0
        for c_idx, v in enumerate(vals):
            if v is None:
                fig.add_annotation(
                    x=c_idx + delta, y=0.0, yanchor="bottom", yshift=4, text="N/A",
                    showarrow=False, font=dict(size=10, color=NEUTRAL_LINE),
                    hovertext=f"{lab} · {cats[c_idx]}: not modeled (N/A)")
    y_hi = max_val * 1.18 if max_val > 0 else 1.0
    fig.update_layout(barmode="group", title="Where the energy went in each run", height=360,
                      hovermode="closest", xaxis_title="Energy category", yaxis_title="Energy over the run (MJ)",
                      xaxis=dict(categoryorder="array", categoryarray=cats),
                      yaxis=dict(range=[0.0, y_hi], rangemode="tozero"))
    return fig


def steady_vs_transient(r, sp):
    """Transient chamber pressure and thrust with the steady-flow prediction drawn as dashed lines."""
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.12, subplot_titles=("Chamber pressure", "Thrust"))
    panels = ((r.p_c / 1e5, sp["p_c"] / 1e5, "Pressure (bar)", "bar", 1),
              (r.thrust / 1e3, sp["thrust"] / 1e3, "Thrust (kN)", "kN", 2))
    for col, (y, ss, yt, unit, digits) in enumerate(panels, start=1):
        fig.add_trace(go.Scatter(
            x=r.t, y=y, name="Transient (ODE)", showlegend=col == 1, legendgroup="tr",
            line=dict(color=COLORS[0], width=2.5),
            hovertemplate=f"%{{y:.{digits}f}} {unit}<extra>Transient (ODE)</extra>"), 1, col)
        fig.add_trace(go.Scatter(
            x=[r.config.valve_open_time, r.config.valve_close_time], y=[ss, ss],
            name="Steady-flow prediction", showlegend=col == 1, legendgroup="ss", mode="lines",
            line=dict(color=COLORS[1], dash="dash", width=2.5),
            hovertemplate=f"%{{y:.{digits}f}} {unit}<extra>Steady-flow prediction</extra>"), 1, col)
        fig.update_xaxes(title_text="Time (s)", row=1, col=col)
        hi = max(float(np.max(y)), float(ss))
        rng = [0.0, hi * 1.24] if col == 2 and hi > 0 else None
        fig.update_yaxes(title_text=yt, range=rng, row=1, col=col)
    fig.update_layout(title="Steady-flow prediction vs. transient simulation", height=380,
                      legend=_inside_legend())
    return fig


def basic_energy_bars(eb):
    """Basic Lab energy balance over the whole run (chamber first law), in kJ or MJ."""
    names = ["Enthalpy into chamber", "Enthalpy into nozzle", "→ jet kinetic energy (work output)",
             "→ leaves as hot exhaust", "Heat lost through wall", "Change in chamber energy ΔU"]
    keys = ["Enthalpy into chamber", "Enthalpy into nozzle", "Jet kinetic energy (work output)",
            "Leaves as hot exhaust", "Heat lost through wall", "Change in chamber energy ΔU"]
    vals = [eb[k] for k in keys]
    big = max(abs(v) for v in vals) or 1.0
    unit, f = ("MJ", 1e-3) if big >= 1e4 else ("kJ", 1.0)
    vals = [v * f for v in vals]
    fig = go.Figure(go.Bar(
        x=vals, y=names, orientation="h",
        marker_color=[SECONDARY_BAR, NEUTRAL_LINE, COLORS[0], COLORS[1], "#8e44ad", COLORS[2]],
        text=[f"{v:.3g} {unit}" for v in vals], textposition="auto",
        hovertemplate=f"%{{y}}: %{{x:.3g}} {unit}<extra>Energy</extra>"))
    fig.update_layout(title="Where the energy goes over the run", height=360, hovermode="closest",
                      xaxis_title=f"Energy over the run ({unit})", yaxis_title="Energy term",
                      yaxis=dict(autorange="reversed"))
    return fig


def nozzle_distributions(profile):
    """Axial Mach number, pressure ratio, and temperature ratio along the nozzle."""
    fig = make_subplots(rows=1, cols=3, horizontal_spacing=0.10,
                        subplot_titles=("Mach number", "Pressure ratio", "Temperature ratio"))
    x = [v * 1000 for v in profile["x"]]
    specs = (("M", "Mach number (-)", "Mach", 2),
             ("p_p0", "Pressure ratio (p / p0)", "p / p0", 3),
             ("T_T0", "Temperature ratio (T / T0)", "T / T0", 3))
    for col, (key, yt, nm, dig) in enumerate(specs, start=1):
        fig.add_trace(go.Scatter(x=x, y=profile[key], name=nm, line=dict(color=COLORS[col - 1], width=2.5),
                                 hovertemplate=f"%{{y:.{dig}f}}<extra>{nm}</extra>"), 1, col)
        fig.add_vline(x=0, line=dict(color=NEUTRAL_LINE, dash="dot"), row=1, col=col)
        fig.update_xaxes(title_text="Distance from throat (mm)", row=1, col=col)
        fig.update_yaxes(title_text=yt, row=1, col=col)
    fig.update_layout(title="Flow properties along the nozzle", height=380, showlegend=False)
    return fig


def jacket_profiles(js, jacket, fuel, cooled=True):
    """Axial distributions through the wall: temperatures and heat flux."""
    x = js.x * 1000
    t_sub = f"Wall and fuel temperatures (gas ~{js.T_aw.max():.0f} K)" if cooled else "Wall temperature"
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.12, subplot_titles=(t_sub, "Wall heat flux"))
    fig.add_trace(go.Scatter(x=x, y=js.T_wg, name="Gas-side wall", line=dict(color="#8e44ad", width=2.5),
                             hovertemplate="%{y:.0f} K<extra>Gas-side wall</extra>"), 1, 1)
    if cooled:
        fig.add_trace(go.Scatter(x=x, y=js.T_wc, name="Coolant-side wall", line=dict(color="#17a398", width=2.5),
                                 hovertemplate="%{y:.0f} K<extra>Coolant-side wall</extra>"), 1, 1)
        fig.add_trace(go.Scatter(x=x, y=js.T_cool, name="Fuel in channels", line=dict(color="#2a6fdb", width=2.5),
                                 hovertemplate="%{y:.0f} K<extra>Fuel in channels</extra>"), 1, 1)
        fig.add_hline(y=fuel.T_limit, line=dict(color="#2a6fdb", dash="dash"), row=1, col=1,
                      annotation_text="fuel limit", annotation_font_size=11, annotation_position="bottom right")
    fig.add_hline(y=jacket.T_wall_limit, line=dict(color="#8e44ad", dash="dash"), row=1, col=1,
                  annotation_text="wall limit", annotation_font_size=11)
    fig.add_trace(go.Scatter(x=x, y=js.q / 1e6, name="Heat flux", line=dict(color="#e4572e", width=2.5),
                             showlegend=False, hovertemplate="%{y:.2f} MW/m²<extra>Heat flux</extra>"), 1, 2)
    for c in (1, 2):
        fig.add_vline(x=0, line=dict(color=NEUTRAL_LINE, dash="dot"), row=1, col=c)
        fig.update_xaxes(title_text="Distance from throat (mm)", row=1, col=c)
    fig.update_yaxes(title_text="Temperature (K)", rangemode="tozero", row=1, col=1)
    fig.update_yaxes(title_text="Heat flux (MW/m²)", row=1, col=2)
    fig.update_layout(title="Temperatures and heat flux along the wall", height=380, legend=_inside_legend())
    return fig


def of_sweep(prop, p_c, pa, nozzle, of_now=None):
    """Isp and flame temperature versus mixture ratio at fixed chamber pressure."""
    ofs = list(prop.of_grid)
    isp = [solve_nozzle(p_c, prop.flame_temperature(o), pa, prop.products(o), nozzle).isp for o in ofs]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=ofs, y=isp, name="Isp", line=dict(color=COLORS[0], width=3),
                             hovertemplate="%{y:.0f} s<extra>Isp</extra>"), secondary_y=False)
    fig.add_trace(go.Scatter(x=ofs, y=list(prop.T_grid), name="Flame temperature",
                             line=dict(color=COLORS[1], dash="dot", width=2.5),
                             hovertemplate="%{y:.0f} K<extra>Flame temperature</extra>"), secondary_y=True)
    if of_now is not None and math.isfinite(of_now):
        fig.add_vline(x=of_now, line=dict(color=NEUTRAL_LINE, dash="dash"), annotation_text="you are here")
    fig.update_xaxes(title_text="Mixture ratio O/F (kg ox / kg fuel)")
    fig.update_yaxes(title_text="Isp (s)", title_font=dict(color=COLORS[0]), tickfont=dict(color=COLORS[0]),
                     secondary_y=False)
    fig.update_yaxes(title_text="Flame temperature (K)", title_font=dict(color=COLORS[1]),
                     tickfont=dict(color=COLORS[1]), secondary_y=True)
    fig.update_layout(title="Specific impulse and flame temperature vs. mixture ratio", height=360)
    return fig, ofs, isp


def energy_bars(r, k):
    """Where the power goes at time index k (energy-balance display)."""
    gas = r.gases[k]
    H = r.mdot_out[k] * gas.cp * r.T_c[k]
    ve2 = 2 * gas.cp * r.T_c[k] * (1 - 1 / (1 + 0.5 * (gas.gamma - 1) * r.Me[k] ** 2)) if r.Me[k] > 0 else 0.0
    ke = 0.5 * r.mdot_out[k] * ve2
    names = ["Enthalpy flow into nozzle", "→ jet kinetic power", "→ leaves as hot exhaust",
             "Heat recycled wall → fuel", "Pump shaft power"]
    vals = [H / 1e6, ke / 1e6, (H - ke) / 1e6, r.Q_regen[k] / 1e6, r.pump_power[k] / 1e6]
    fig = go.Figure(go.Bar(
        x=vals, y=names, orientation="h",
        marker_color=[SECONDARY_BAR, COLORS[0], COLORS[1], "#8e44ad", "#17a398"],
        text=[f"{v:.2f} MW" for v in vals], textposition="auto",
        hovertemplate="%{y}: %{x:.2f} MW<extra>Power</extra>"))
    fig.update_layout(title="Where the power goes at this instant", height=360, hovermode="closest",
                      xaxis_title="Power (MW)", yaxis_title="Power flow", yaxis=dict(autorange="reversed"))
    return fig


# ==========================================================================
# Climb, power cycle, sweeps
# ==========================================================================
def climb_history(r):
    """Altitude, back pressure vs exit pressure, and Isp during a climbing burn."""
    burn = r.mdot_out > 0
    fig = make_subplots(rows=1, cols=3, horizontal_spacing=0.11,
                        subplot_titles=("Altitude", "Exit vs. ambient pressure", "Specific impulse"))
    fig.add_trace(go.Scatter(x=r.t, y=r.altitude / 1000, name="Altitude",
                             line=dict(color=COLORS[2], width=2.5),
                             hovertemplate="%{y:.1f} km<extra>Altitude</extra>"), 1, 1)
    fig.add_trace(go.Scatter(x=r.t, y=r.pa / 1e5, name="Ambient pressure",
                             line=dict(color=NEUTRAL_LINE, width=2),
                             hovertemplate="%{y:.2f} bar<extra>Ambient pressure</extra>"), 1, 2)
    fig.add_trace(go.Scatter(x=r.t[burn], y=r.pe[burn] / 1e5, name="Nozzle exit pressure",
                             line=dict(color=COLORS[1], width=2.5),
                             hovertemplate="%{y:.2f} bar<extra>Nozzle exit pressure</extra>"), 1, 2)
    fig.add_trace(go.Scatter(x=r.t, y=0.4 * r.pa / 1e5, name="0.4 pa limit",
                             line=dict(color=NEUTRAL_LINE, dash="dot", width=2),
                             hovertemplate="%{y:.2f} bar<extra>Separation limit</extra>"), 1, 2)
    fig.add_trace(go.Scatter(x=r.t[burn], y=r.isp[burn], name="Isp",
                             line=dict(color=COLORS[0], width=2.5),
                             hovertemplate="%{y:.0f} s<extra>Isp</extra>"), 1, 3)
    isp_hi = float(np.max(r.isp[burn])) if np.any(burn) else 350.0
    fig.update_yaxes(title_text="Altitude (km)", row=1, col=1)
    fig.update_yaxes(title_text="Pressure (bar)", type="log", dtick=1, row=1, col=2)
    fig.update_yaxes(title_text="Isp (s)", range=[0.0, isp_hi * 1.52], row=1, col=3)
    fig.update_xaxes(title_text="Time (s)")
    fig.update_layout(title="Conditions during the climbing burn", height=380, legend=_inside_legend())
    return fig


def power_balance_history(r):
    """Pump shaft power vs power delivered to the pumps (and GG flow or Isp) over the run."""
    gg = r.config.turbopump.cycle == "gas_generator"
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.12,
                        subplot_titles=("Shaft power", "Gas-generator flow" if gg else "Specific impulse"))
    w_pump = r.pump_power / 1e3
    w_turb_raw = r.turbine_power if r.turbine_power is not None else np.zeros_like(r.t)
    w_del = np.array([delivered_power(r.config, float(w)) for w in w_turb_raw], dtype=float) / 1e3
    eta_m = getattr(r.config.turbopump, "mechanical_efficiency", 1.0)
    fig.add_trace(go.Scatter(x=r.t, y=w_pump, name="Pumps need",
                             line=dict(color="#17a398", width=2.5),
                             hovertemplate="%{y:.2f} kW<extra>Pumps need</extra>"), 1, 1)
    fig.add_trace(go.Scatter(x=r.t, y=w_del, name="Power delivered to pumps",
                             line=dict(color=COLORS[1], dash="dash", width=2.5),
                             hovertemplate=(f"%{{y:.2f}} kW (η_m = {eta_m:.2f})"
                                            "<extra>Power delivered to pumps</extra>")), 1, 1)
    p_hi = max(float(np.max(w_pump)) if w_pump.size else 0.0, float(np.max(w_del)) if w_del.size else 0.0)
    if gg:
        mgg_plot = [float(v) if np.isfinite(v) else None for v in r.mdot_gg]
        gg_vals = [v for v in mgg_plot if v is not None]
        fig.add_trace(go.Scatter(x=r.t, y=mgg_plot, name="Gas-generator flow",
                                 line=dict(color="#8e44ad", width=2.5),
                                 hovertemplate="%{y:.2f} kg/s<extra>Gas-generator flow</extra>"), 1, 2)
        gg_hi = max(gg_vals) if gg_vals else 1.0
        fig.update_yaxes(title_text="Mass flow (kg/s)", range=[0.0, max(gg_hi, 0.05) * 1.42], row=1, col=2)
    else:
        b = r.mdot_out > 0
        fig.add_trace(go.Scatter(x=r.t[b], y=r.isp[b], name="Isp", line=dict(color=COLORS[0], width=2.5),
                                 hovertemplate="%{y:.0f} s<extra>Isp</extra>"), 1, 2)
        isp_hi = float(np.max(r.isp[b])) if np.any(b) else 350.0
        fig.update_yaxes(title_text="Isp (s)", range=[0.0, isp_hi * 1.38], row=1, col=2)
    fig.update_yaxes(title_text="Power (kW)", range=[0.0, max(p_hi, 1.0) * 1.18] if p_hi > 0 else None, row=1, col=1)
    fig.update_xaxes(title_text="Time (s)")
    fig.update_layout(title="Turbopump power balance", height=380, legend=_inside_legend())
    return fig


def sweep_figure(rows, param, metrics, limits=None):
    """Small multiples: each chosen metric against the swept parameter."""
    n = len(metrics)
    cols = 2 if n > 1 else 1
    nrows = max(math.ceil(n / cols), 1)
    if n <= 1:
        v_space, height = 0.12, 360
        top_margin = 82
    elif nrows == 1:
        v_space, height = 0.12, 380
        top_margin = 88
    else:
        row_h, gap_px, top_margin, bot_margin = 225, 92, 98, 55
        plot_h = nrows * row_h + (nrows - 1) * gap_px
        v_space = gap_px / plot_h
        height = plot_h + top_margin + bot_margin
    fig = make_subplots(rows=nrows, cols=cols, subplot_titles=[_label(m) for m in metrics],
                        vertical_spacing=v_space, horizontal_spacing=0.15 if cols > 1 else 0.0)
    x = [r[param] for r in rows]
    limits = limits or {}
    x_disp = _label(param)
    for i, m in enumerate(metrics):
        row, col = i // cols + 1, i % cols + 1
        m_disp, unit = _split_unit(m)
        digits = _digits_for(unit)
        suffix = f" {unit}" if unit else ""
        fig.add_trace(go.Scatter(
            x=x, y=[r.get(m) for r in rows], mode="lines+markers", name=m_disp,
            line=dict(color=COLORS[0], width=2.5), marker=dict(size=6), showlegend=False,
            hovertemplate=f"%{{y:.{digits}f}}{suffix}<extra>{m_disp}</extra>"), row, col)
        if m in limits:
            fig.add_hline(y=limits[m][0], line=dict(color="#8e44ad", dash="dash"), row=row, col=col,
                          annotation_text=limits[m][1], annotation_font_size=11,
                          annotation_position="top left", annotation_bgcolor=_ann_bg())
        fig.update_yaxes(title_text=_label(m), row=row, col=col)
        fig.update_xaxes(title_text=x_disp, row=row, col=col)
    fig.update_layout(
        title=dict(text=f"How the engine responds to {x_disp}", y=1.0 - 18.0 / height, yanchor="top"),
        margin=dict(l=60, r=30, t=top_margin, b=55),
        height=height)
    return fig


# ==========================================================================
# Investigations Lab (data from core/investigations.py)
# ==========================================================================
def _sub(rows, cols, titles, **kw):
    return make_subplots(rows=rows, cols=cols, subplot_titles=titles, **kw)


def inv_mixture_figure(d):
    """Specific impulse and flame temperature vs. O/F next to a LOX valve sweep."""
    fig = _sub(1, 2, ("Fixed chamber pressure", "LOX mixing-valve sweep"),
               specs=[[{"secondary_y": True}, {"secondary_y": True}]], horizontal_spacing=0.26)
    m = d["map"]
    fig.add_trace(go.Scatter(
        x=[r["of"] for r in m], y=[r["isp"] for r in m], name="Isp vs O/F (fixed p_c)",
        line=dict(color=COLORS[0], width=2.5),
        hovertemplate="%{y:.0f} s<extra>Isp vs O/F (fixed p_c)</extra>"), 1, 1)
    fig.add_trace(go.Scatter(
        x=[r["of"] for r in m], y=[r["T_flame"] for r in m], name="Flame T vs O/F",
        line=dict(color=COLORS[1], dash="dot", width=2.5),
        hovertemplate="%{y:.0f} K<extra>Flame T vs O/F</extra>"), 1, 1, secondary_y=True)
    fig.add_vline(x=d["best_isp_of"], line=dict(color=COLORS[0], dash="dash"), row=1, col=1,
                  annotation_text="best Isp", annotation_font_size=11, annotation_position="bottom left")
    fig.add_vline(x=d["peak_T_of"], line=dict(color=COLORS[1], dash="dash"), row=1, col=1,
                  annotation_text="peak T", annotation_font_size=11, annotation_position="bottom right")
    v = d["valve_sweep"]
    ofs = [r["of"] for r in v]
    isps = [r["isp"] for r in v]
    walls = [r["Twg_max"] for r in v]
    fig.add_trace(go.Scatter(
        x=[r["ox_valve_pct"] for r in v], y=isps, name="Isp (LOX valve sweep)",
        mode="lines+markers", line=dict(color=COLORS[0], width=2.5), customdata=ofs,
        hovertemplate="valve %{x}% · O/F %{customdata:.2f} · %{y:.0f} s<extra>Isp (LOX valve sweep)</extra>"),
        1, 2)
    fig.add_trace(go.Scatter(
        x=[r["ox_valve_pct"] for r in v], y=walls, name="Hottest wall (LOX valve sweep)",
        mode="lines+markers", line=dict(color="#8e44ad", width=2.5), customdata=ofs,
        hovertemplate=("valve %{x}% · O/F %{customdata:.2f} · %{y:.0f} K"
                       "<extra>Hottest wall (LOX valve sweep)</extra>")),
        1, 2, secondary_y=True)
    last = v[-1]
    fig.add_annotation(
        x=last["ox_valve_pct"], y=last["isp"], row=1, col=2, secondary_y=False,
        text=f"O/F {last['of']:.2f} at full open;<br>best Isp needs {d['best_isp_of']:.2f}",
        showarrow=True, arrowhead=2, ax=-60, ay=52, font=dict(size=10.5), bgcolor=_ann_bg())
    fig.update_xaxes(title_text="Mixture ratio O/F", row=1, col=1)
    fig.update_xaxes(title_text="LOX valve opening (%)", row=1, col=2)
    for col, (t1, c1, t2, c2) in ((1, ("Isp (s)", COLORS[0], "Flame temperature (K)", COLORS[1])),
                                  (2, ("Isp (s)", COLORS[0], "Hottest wall (K)", "#8e44ad"))):
        fig.update_yaxes(title_text=t1, title_font=dict(color=c1), tickfont=dict(color=c1),
                         row=1, col=col, secondary_y=False)
        fig.update_yaxes(title_text=t2, title_font=dict(color=c2), tickfont=dict(color=c2),
                         row=1, col=col, secondary_y=True)
    isp_lo, isp_hi = min(isps), max(isps)
    wall_lo, wall_hi = min(walls), max(walls)
    fig.update_yaxes(range=[isp_lo - 0.1 * (isp_hi - isp_lo), isp_hi + 0.72 * (isp_hi - isp_lo)],
                     row=1, col=2, secondary_y=False)
    fig.update_yaxes(range=[wall_lo - 0.1 * (wall_hi - wall_lo), wall_hi + 0.72 * (wall_hi - wall_lo)],
                     row=1, col=2, secondary_y=True)
    x_right = (fig.layout.xaxis2.domain[1] - 0.01) if fig.layout.xaxis2.domain else 0.93
    fig.update_layout(title="How mixture ratio sets specific impulse and wall temperature", height=420,
                      margin=dict(l=60, r=60, t=82, b=50), legend={**_inside_legend(), "x": x_right})
    return fig


def inv_cooling_figure(rows):
    """Regenerative cooling vs. bare wall across all three propellants."""
    props = list(dict.fromkeys(r["propellant"] for r in rows))
    fig = _sub(1, 3, ("Hottest gas-side wall", "Fuel at injector", "Specific impulse"), horizontal_spacing=0.11)
    for cool, col in (("regen", COLORS[2]), ("none", COLORS[1])):
        rr = {r["propellant"]: r for r in rows if r["cooling"] == cool}
        name = "Regenerative jacket" if cool == "regen" else "Bare wall"
        fig.add_trace(go.Bar(
            x=props, y=[rr[p]["Twg_max"] for p in props], name=name, legendgroup=cool, marker_color=col,
            text=[f"{rr[p]['Twg_max']:.0f} K" for p in props], textposition="outside",
            textfont=dict(size=9), cliponaxis=False,
            hovertemplate=f"%{{x}}: %{{y:.0f}} K<extra>{name}</extra>"), 1, 1)
        fig.add_trace(go.Bar(
            x=props, y=[rr[p]["T_fuel_out"] for p in props], name=name, legendgroup=cool, marker_color=col,
            text=[f"{rr[p]['T_fuel_out']:.0f} K" for p in props], textposition="outside",
            textfont=dict(size=9), cliponaxis=False, showlegend=False,
            hovertemplate=f"%{{x}}: %{{y:.0f}} K<extra>{name}</extra>"), 1, 2)
        fig.add_trace(go.Bar(
            x=props, y=[rr[p]["isp"] for p in props], name=name, legendgroup=cool, marker_color=col,
            text=[f"{rr[p]['isp']:.0f} s" for p in props], textposition="outside",
            textfont=dict(size=9), cliponaxis=False, showlegend=False,
            hovertemplate=f"%{{x}}: %{{y:.0f}} s<extra>{name}</extra>"), 1, 3)
    wlim = rows[0]["wall_limit"]
    fig.add_hline(y=wlim, line=dict(color="#8e44ad", dash="dash"), row=1, col=1,
                  annotation_text=f"Copper limit {wlim:.0f} K", annotation_font_size=11,
                  annotation_position="top left", annotation_bgcolor=_ann_bg())
    for col in (1, 2, 3):
        fig.update_xaxes(title_text="Propellant", row=1, col=col)
    fig.update_yaxes(title_text="Hottest wall (K)", range=[0, max(r["Twg_max"] for r in rows) * 1.22], row=1, col=1)
    fig.update_yaxes(title_text="Fuel at injector (K)",
                     range=[0, max(r["T_fuel_out"] for r in rows) * 1.22], row=1, col=2)
    fig.update_yaxes(title_text="Isp (s)", range=[0, max(r["isp"] for r in rows) * 1.24], row=1, col=3)
    fig.update_layout(barmode="group", title="Regenerative jacket vs. bare wall across propellants",
                      height=420, hovermode="closest", margin=dict(l=60, r=30, t=108, b=50),
                      legend=dict(orientation="h", x=0.0, y=1.11, xanchor="left", yanchor="bottom",
                                  bgcolor="rgba(0,0,0,0)", groupclick="togglegroup"))
    return fig


def inv_channels_figure(d):
    """Cooling-channel count and height trade-offs on wall temperature, pressure drop, and pump power."""
    fig = _sub(2, 3, ("Count → hottest wall", "Count → jacket Δp", "Count → pump power",
                      "Height → hottest wall", "Height → jacket Δp", "Height → pump power"),
               vertical_spacing=0.23, horizontal_spacing=0.10)
    jk = CoolingJacket()
    n_max = math.floor(math.pi * (0.062 + 2.0 * jk.wall_thickness) / (jk.channel_width + 5e-4))
    for row, rows, key, lab in ((1, d["count"], "n_channels", "Number of channels"),
                                (2, d["height"], "h_mm", "Channel height (mm)")):
        x = [r[key] for r in rows]
        for col, (k, c, yt, unit, dig) in enumerate(
                (("Twg_max", "#8e44ad", "Hottest wall (K)", "K", 0),
                 ("dp_jacket_bar", COLORS[0], "Jacket Δp (bar)", "bar", 1),
                 ("pump_kW", "#17a398", "Pump power (kW)", "kW", 1)), 1):
            fig.add_trace(go.Scatter(
                x=x, y=[r[k] for r in rows], mode="lines+markers", line=dict(color=c, width=2.5),
                showlegend=False, hovertemplate=f"%{{y:.{dig}f}} {unit}<extra>{yt}</extra>"), row, col)
            fig.update_xaxes(title_text=lab, row=row, col=col)
            fig.update_yaxes(title_text=yt, row=row, col=col)
        wlim = rows[0]["wall_limit"]
        fig.add_hline(y=wlim, line=dict(color="#8e44ad", dash="dash"), row=row, col=1,
                      annotation_text=f"{wlim:.0f} K limit", annotation_font_size=11,
                      annotation_position="top left", annotation_bgcolor=_ann_bg())
        opt = min(rows, key=lambda r: r["Twg_max"])
        fig.add_trace(go.Scatter(
            x=[opt[key]], y=[opt["Twg_max"]], mode="markers",
            marker=dict(symbol="star", size=12, color="#e4572e", line=dict(color=NEUTRAL_LINE, width=1)),
            name="Optimum", showlegend=False,
            hovertemplate=f"optimum: {opt[key]:g}, {opt['Twg_max']:.0f} K<extra>Optimum</extra>"), row, col=1)
        fig.add_annotation(x=opt[key], y=opt["Twg_max"], text=f"optimum ({opt[key]:g}, {opt['Twg_max']:.0f} K)",
                           showarrow=True, arrowhead=2, ax=-35 if row == 1 else 45, ay=-26,
                           font=dict(size=10.5), bgcolor=_ann_bg(), row=row, col=1)
    fig.add_vline(x=n_max, line=dict(color="#e4572e", dash="dot"), row=1, col=1,
                  annotation_text="channels stop fitting", annotation_font_size=11,
                  annotation_position="top left", annotation_bgcolor=_ann_bg())
    fig.update_xaxes(range=[min(r["n_channels"] for r in d["count"]) - 3, n_max + 5], row=1, col=1)
    fig.update_layout(title="Cooling-channel count and height trade-offs", height=600)
    return fig


def inv_expansion_figure(d):
    """Specific impulse and thrust vs. expansion ratio across five altitudes."""
    fig = _sub(1, 2, ("Specific impulse", "Thrust"), horizontal_spacing=0.12)
    rows = (d or {}).get("rows", []) if isinstance(d, dict) else (d or [])
    alts = list(dict.fromkeys(r["alt"] for r in rows))
    best = d.get("best", {}) if isinstance(d, dict) else {}
    for i, a in enumerate(alts):
        rr = [r for r in rows if r["alt"] == a]
        c = COLORS[i % len(COLORS)]
        regs = [r["regime"] for r in rr]
        fig.add_trace(go.Scatter(
            x=[r["eps"] for r in rr], y=[r["isp"] for r in rr], name=a, legendgroup=a, mode="lines+markers",
            line=dict(color=c, width=2.5),
            marker=dict(symbol=["x" if r["separation_risk"] else "circle" for r in rr], size=7),
            customdata=regs,
            hovertemplate=f"ε=%{{x}} · %{{y:.0f}} s · %{{customdata}}<extra>{a}</extra>"), 1, 1)
        fig.add_trace(go.Scatter(
            x=[r["eps"] for r in rr], y=[r["thrust_kN"] for r in rr], name=a, legendgroup=a, showlegend=False,
            mode="lines", line=dict(color=c, width=2.5), customdata=regs,
            hovertemplate=f"ε=%{{x}} · %{{y:.2f}} kN · %{{customdata}}<extra>{a}</extra>"), 1, 2)
        if a in best and best[a]["pa_bar"] > 0:
            b = best[a]
            fig.add_trace(go.Scatter(
                x=[b["eps"]], y=[b["isp"]], name=a, legendgroup=a, mode="markers",
                marker=dict(symbol="circle", size=11, color=c, line=dict(color=NEUTRAL_LINE, width=1.2)),
                showlegend=False, hovertemplate=f"best: ε={b['eps']} · {b['isp']:.0f} s<extra>{a}</extra>"), 1, 1)
    fig.add_trace(go.Scatter(
        x=[None], y=[None], mode="markers", marker=dict(symbol="x", size=8, color=NEUTRAL_LINE),
        legendgroup="separation_risk", name="✕ = flow separation risk (p_e < 0.4 p_a)"), 1, 1)
    fig.update_xaxes(type="log", title_text="Expansion ratio Ae/At")
    finite_isps = [r["isp"] for r in rows if r.get("isp") is not None and math.isfinite(r["isp"])]
    if finite_isps:
        isp_lo, isp_hi = min(finite_isps), max(finite_isps)
        pad = 0.08 * ((isp_hi - isp_lo) or 1.0)
        y0 = max(0.0, isp_lo - pad) if isp_lo >= 0 else isp_lo - pad
        fig.update_yaxes(title_text="Isp (s)", range=[y0, isp_hi + pad], row=1, col=1)
    else:
        fig.update_yaxes(title_text="Isp (s)", row=1, col=1)
    finite_thrust = [r["thrust_kN"] for r in rows if r.get("thrust_kN") is not None and math.isfinite(r["thrust_kN"])]
    if finite_thrust:
        fig.update_yaxes(title_text="Thrust (kN)", range=[0.0, max(finite_thrust) * 1.15], row=1, col=2)
    else:
        fig.update_yaxes(title_text="Thrust (kN)", row=1, col=2)
    fig.update_layout(title="Specific impulse and thrust vs. expansion ratio and altitude", height=430,
                      hovermode="closest", margin=dict(l=60, r=30, t=124, b=50),
                      legend=dict(orientation="h", x=0.0, y=1.12, xanchor="left", yanchor="bottom",
                                  bgcolor="rgba(0,0,0,0)", groupclick="togglegroup"))
    return fig


def inv_lstar_figure(rows):
    """Chamber start-up rise time vs. characteristic length L* against first-order filling theory."""
    fig = go.Figure()
    if not rows:
        fig.add_annotation(text="No observations available.", xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False)
        fig.update_layout(title="Chamber start-up time vs. characteristic length L*", height=370,
                          margin=dict(l=60, r=30, t=88, b=50),
                          xaxis_title="Characteristic length L* (m)", yaxis_title="Time (ms)")
        return fig
    x = [r["L_star"] for r in rows]
    ratios = [r["t90_ms"] / r["t90_theory_ms"] for r in rows if r.get("t90_theory_ms")]
    mean_r = (sum(ratios) / len(ratios)) if ratios else 1.0
    fig.add_trace(go.Scatter(
        x=x, y=[r["t90_ms"] for r in rows], name="Simulated rise time",
        mode="lines+markers", line=dict(color=COLORS[0], width=3),
        hovertemplate="%{y:.2f} ms<extra>Simulated rise time</extra>"))
    fig.add_trace(go.Scatter(
        x=x, y=[r["t90_theory_ms"] for r in rows], name="First-order estimate",
        line=dict(color=NEUTRAL_LINE, dash="dash", width=2),
        hovertemplate="%{y:.2f} ms<extra>First-order estimate</extra>"))
    fig.add_trace(go.Scatter(
        x=x, y=[r["t90_theory_ms"] * mean_r for r in rows], name=f"Estimate × {mean_r:.2f}",
        line=dict(color=COLORS[2], dash="dashdot", width=2.5),
        hovertemplate=f"%{{y:.2f}} ms<extra>Estimate × {mean_r:.2f}</extra>"))
    fig.add_trace(go.Scatter(
        x=x, y=[r["tau_ms"] for r in rows], name="Time constant τ (ref)",
        line=dict(color=NEUTRAL_LINE, dash="dot", width=1.5),
        hovertemplate="%{y:.2f} ms<extra>Time constant τ</extra>"))
    mid = rows[len(rows) // 2]
    fig.add_annotation(x=mid["L_star"], y=mid["t90_ms"],
                       text=f"simulated = {mean_r:.2f} × estimate at every L*",
                       showarrow=True, arrowhead=2, ax=30, ay=-35, font=dict(size=10.5), bgcolor=_ann_bg())
    fig.update_xaxes(rangemode="tozero")
    fig.update_yaxes(rangemode="tozero")
    fig.update_layout(title="Chamber start-up time vs. characteristic length L*", height=370,
                      margin=dict(l=60, r=30, t=88, b=50),
                      xaxis_title="Characteristic length L* (m)", yaxis_title="Time (ms)")
    return fig


def engine_energy_bars(eb):
    """Full Engine energy over the whole run, in MJ."""
    keys = ["Enthalpy into chamber", "Enthalpy into nozzle", "Jet kinetic energy (work output)",
            "Leaves as hot exhaust", "Heat recycled wall → fuel", "Pump work"]
    names = ["Enthalpy into chamber (incl. jacket heat)", "Enthalpy into nozzle",
             "→ jet kinetic energy (work output)", "→ leaves as hot exhaust",
             "Heat recycled wall → fuel", "Pump work"]
    colors = [SECONDARY_BAR, NEUTRAL_LINE, COLORS[0], COLORS[1], "#8e44ad", "#17a398"]
    if "Turbine work" in eb:
        keys.append("Turbine work")
        names.append("Turbine work")
        colors.append(COLORS[3])
    vals = [eb[k] for k in keys]
    fig = go.Figure(go.Bar(
        x=vals, y=names, orientation="h", marker_color=colors,
        text=[f"{v:.3g} MJ" for v in vals], textposition="auto",
        hovertemplate="%{y}: %{x:.3g} MJ<extra>Energy</extra>"))
    fig.update_layout(title="Where the energy goes over the whole run", height=360, hovermode="closest",
                      xaxis_title="Energy over the run (MJ) — log scale", xaxis_type="log",
                      yaxis_title="Energy term", yaxis=dict(autorange="reversed"))
    return fig


# ==========================================================================
# Engine Explorer
# ==========================================================================
def pressure_budget(res, k):
    """Where each line's pump pressure goes: chamber, injector, jacket, valve (and expander turbine)."""
    c = res.config
    fuel, ox = c.propellant.fuel, c.propellant.ox
    s = res.stroke[k]

    def valve_dp(m, rho, cda, opening):
        a = cda * opening * s
        return m * m / (2 * rho * a * a) if a > 1e-12 and m > 0 else 0.0

    lines = {
        "Fuel line": [("Chamber pressure", res.p_c[k]), ("Injector Δp", res.dp_inj_fuel[k]),
                      ("Cooling jacket Δp", res.dp_jacket[k]),
                      ("Mixing valve Δp", valve_dp(res.mdot_f[k], fuel.rho, c.valve_cda_fuel, c.fuel_valve))],
        "LOX line": [("Chamber pressure", res.p_c[k]), ("Injector Δp", res.dp_inj_ox[k]),
                     ("Cooling jacket Δp", 0.0),
                     ("Mixing valve Δp", valve_dp(res.mdot_ox[k], ox.rho, c.valve_cda_ox, c.ox_valve))],
    }
    supply = {"Fuel line": c.p_fuel_supply, "LOX line": c.p_ox_supply}
    for name, parts in lines.items():          # whatever is left over: the expander turbine (or rounding)
        rest = supply[name] - sum(v for _, v in parts)
        parts.append(("Turbine Δp" if (name == "Fuel line" and c.turbopump.cycle == "expander") else "Other",
                      max(rest, 0.0)))
    colors = {"Chamber pressure": "#2a6fdb", "Injector Δp": "#17a398", "Cooling jacket Δp": "#8e44ad",
              "Mixing valve Δp": "#f3a712", "Turbine Δp": "#e4572e", "Other": "#cbd5e1"}
    fig = go.Figure()
    for seg in colors:
        vals = [dict(p)[seg] / 1e5 if seg in dict(p) else 0.0 for p in lines.values()]
        if max(vals) < 0.05:
            continue
        fig.add_trace(go.Bar(
            y=list(lines), x=vals, name=seg, orientation="h", marker_color=colors[seg],
            text=[f"{v:.1f} bar" if v >= 3.0 else "" for v in vals], textposition="auto",
            hovertemplate=f"%{{x:.1f}} bar<extra>{seg}</extra>"))
    fig.update_layout(barmode="stack", title="Where the pump pressure goes", height=360, hovermode="closest",
                      xaxis_title="Pressure (bar)", yaxis_title="Propellant line")
    return fig


def jacket_cross_section(cfg):
    """Cut through the engine at the throat: hot gas, liner material, and coolant channels if enabled."""
    j = cfg.jacket
    cooled = getattr(cfg, "cooling", "regen") == "regen"
    rt = cfg.nozzle.throat_diameter / 2 * 1000            # mm
    tw, w, h = j.wall_thickness * 1000, j.channel_width * 1000, j.channel_height * 1000
    wall_col = "#b45309" if "copper" in j.material.lower() else "#64748b"
    r1 = rt + tw
    r2 = r1 + h if cooled else r1
    fig = go.Figure()
    th = np.linspace(0, 2 * np.pi, 200)
    fig.add_trace(go.Scatter(x=rt * np.cos(th), y=rt * np.sin(th), fill="toself", fillcolor="#fb923c",
                             line=dict(color="#ea580c"), name="Hot gas", hoverinfo="name"))
    outer = r2 * 1.06 if cooled else r1
    ring_x = np.concatenate([outer * np.cos(th), rt * np.cos(th[::-1])])
    ring_y = np.concatenate([outer * np.sin(th), rt * np.sin(th[::-1])])
    if cooled:
        fig.add_trace(go.Scatter(x=ring_x, y=ring_y, fill="toself", fillcolor=wall_col, line=dict(width=0),
                                 name=f"{j.material} liner + ribs", hoverinfo="name"))
        xs, ys = [], []
        for i in range(j.n_channels):
            a = 2 * np.pi * i / j.n_channels
            half = (w / 2) / r1
            corners = [(r1, a - half), (r2, a - (w / 2) / r2), (r2, a + (w / 2) / r2),
                       (r1, a + half), (r1, a - half)]
            xs += [r * np.cos(t) for r, t in corners] + [None]
            ys += [r * np.sin(t) for r, t in corners] + [None]
        fig.add_trace(go.Scatter(x=xs, y=ys, fill="toself", fillcolor="#38bdf8",
                                 line=dict(color="#0284c7", width=0.5),
                                 name=f"{j.n_channels} coolant channels", hoverinfo="name"))
        title = (f"Cross-section at the throat ({j.material}, {j.n_channels} channels, "
                 f"{w:.1f} × {h:.1f} mm, wall {tw:.1f} mm)")
    else:
        fig.add_trace(go.Scatter(x=ring_x, y=ring_y, fill="toself", fillcolor=wall_col, line=dict(width=0),
                                 name=f"{j.material} bare wall (cooling off)", hoverinfo="name"))
        fig.add_annotation(x=0.5, y=0.03, xref="paper", yref="paper", showarrow=False,
                           text="Cooling off (bare wall · no coolant channels)",
                           font=dict(size=11.5, color=NEUTRAL_LINE), bgcolor=_ann_bg())
        title = f"Cross-section at the throat — bare wall, cooling off ({j.material}, wall {tw:.1f} mm)"
    lim = outer * 1.15
    fig.update_layout(title=title, height=360, hovermode="closest",
                      xaxis=dict(range=[-lim, lim], scaleanchor="y", title="Radial position (mm)"),
                      yaxis=dict(range=[-lim, lim], title="Radial position (mm)"))
    return fig


def isp_vs_altitude(rows):
    """Isp and thrust of one engine at increasing altitude, coloured by nozzle regime."""
    h = [r["h_km"] for r in rows]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(
        x=h, y=[r["isp"] for r in rows], name="Isp", mode="lines+markers",
        line=dict(color=COLORS[0], width=3), customdata=[r["regime"] for r in rows],
        hovertemplate="%{x:.0f} km · %{y:.0f} s<br>%{customdata}<extra>Isp</extra>"))
    fig.add_trace(go.Scatter(
        x=h, y=[r["thrust"] for r in rows], name="Thrust", mode="lines",
        line=dict(color=COLORS[1], width=2, dash="dot"),
        hovertemplate="%{y:.2f} kN<extra>Thrust</extra>"), secondary_y=True)
    ideal = [r["h_km"] for r in rows if r["regime"].startswith("Ideally")]
    if ideal:
        fig.add_vline(x=ideal[0], line=dict(color="#16a34a", dash="dash"), annotation_text="ideally expanded",
                      annotation_font=dict(color="#16a34a"))
    fig.update_layout(title="The same nozzle at different altitudes", height=360, hovermode="x unified",
                      xaxis_title="Altitude (km)")
    fig.update_yaxes(title_text="Isp (s)", title_font=dict(color=COLORS[0]), tickfont=dict(color=COLORS[0]),
                     secondary_y=False)
    fig.update_yaxes(title_text="Thrust (kN)", title_font=dict(color=COLORS[1]), tickfont=dict(color=COLORS[1]),
                     secondary_y=True)
    return fig
