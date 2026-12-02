"""Plotly figures: time histories, nozzle axial distributions, comparison overlays."""
from __future__ import annotations
import numpy as np
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

from core.transient import SimResult

COLORS = ["#2a6fdb", "#e4572e", "#17a398", "#f3a712", "#8e44ad"]

# --------------------------------------------------------------------------------------------
# One friendly look for every chart: large readable text, light grid, a single hover box that
# shows every curve's value at once, legend on top. (The app passes theme=None to Streamlit so
# this template is used instead of Streamlit's own chart theme.)
# --------------------------------------------------------------------------------------------
def _template(dark):
    ink, sub, grid, line, bg = (("#e2e8f0", "#cbd5e1", "#262c38", "#3b4252", "#0e1117") if dark else
                                ("#1e293b", "#334155", "#e9edf2", "#b8c2cc", "white"))
    axis = dict(showgrid=True, gridcolor=grid, zeroline=False, linecolor=line, ticks="outside", tickcolor=line,
                title=dict(font=dict(size=14, color=sub)), automargin=True)
    return go.layout.Template(layout=dict(
        font=dict(family="Inter, Segoe UI, Helvetica Neue, Arial, sans-serif", size=14, color=ink),
        title=dict(font=dict(size=17, color=ink), x=0.0, xanchor="left"),
        colorway=COLORS, paper_bgcolor=bg, plot_bgcolor=bg, xaxis=axis, yaxis=axis,
        hovermode="x unified", hoverlabel=dict(bgcolor="#0f172a" if dark else "white", font=dict(size=13)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0.0, bgcolor="rgba(0,0,0,0)",
                    font=dict(size=13)),
        margin=dict(l=60, r=30, t=70, b=50)))


pio.templates["lab"] = _template(False)
pio.templates["lab_dark"] = _template(True)
pio.templates.default = "plotly_white+lab"
DARK = False


def set_theme(dark: bool):
    """Match the charts to Streamlit's light or dark theme (called by the app on every run)."""
    global DARK
    DARK = bool(dark)
    pio.templates.default = "plotly_dark+lab_dark" if DARK else "plotly_white+lab"


def simple_chart(x, series, title, y_title, x_title="Time (s)", height=360, hlines=(), y_range=None,
                 vlines=()):
    """
    One clean line chart: `series` is a list of dicts with keys y, name, and optional color, dash, unit.
    `hlines`/`vlines`: (value, label, color) reference lines with plain-language labels.
    """
    fig = go.Figure()
    for s in series:
        unit = s.get("unit", "")
        fig.add_trace(go.Scatter(x=x if s.get("x") is None else s["x"], y=s["y"], name=s["name"], mode="lines",
                                 line=dict(color=s.get("color"), dash=s.get("dash", "solid"), width=s.get("width", 3)),
                                 hovertemplate=f"%{{y:.{s.get('digits', 2)}f}} {unit}<extra>{s['name']}</extra>"))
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


def _burn_window(r):
    """Shaded 'valves open' band for time charts."""
    c = r.config
    return c.valve_open_time, c.valve_close_time


def _shade_burn(fig, r):
    t0, t1 = _burn_window(r)
    fig.add_vrect(x0=t0, x1=t1, fillcolor="#2a6fdb", opacity=0.05, line_width=0,
                  annotation_text="valves open", annotation_position="top left",
                  annotation_font=dict(size=12, color="#64748b"))
    return fig


def engine_tabs(r):
    """Full Engine time history as separate, single-topic charts: [(tab label, figure, what-to-look-for)]."""
    c = r.config
    t = r.t
    burn = r.mdot_out > 0
    tabs = [
        ("Chamber pressure", simple_chart(t, [dict(y=r.p_c / 1e5, name="Chamber pressure", color=COLORS[0], unit="bar",
                                                   digits=1)],
                                          "Chamber pressure over the run", "Pressure (bar)"),
         "The chamber fills in a few milliseconds after the valves open, holds a steady level, then empties at "
         "shutdown. That fill-hold-empty shape is the transient part of the engine."),
        ("Thrust", simple_chart(t, [dict(y=r.thrust / 1e3, name="Thrust", color=COLORS[1], unit="kN", digits=2)],
                                "Thrust over the run", "Thrust (kN)"),
         "Thrust follows chamber pressure closely: F ≈ C_F · p_c · A_t."),
        ("Efficiency (Isp)", simple_chart(t[burn], [dict(y=r.isp[burn], name="Isp", color=COLORS[0], unit="s", digits=1)]
                                          + ([dict(y=r.isp_system[burn], name="System Isp (incl. gas generator)",
                                                   color=COLORS[4], dash="dash", unit="s", digits=1)]
                                             if c.turbopump.cycle == "gas_generator" else []),
                                          "Specific impulse: thrust per unit of propellant flow", "Isp (s)"),
         "Higher Isp = more thrust from every kilogram of propellant. It rises during a climb as the air thins."),
        ("Propellant flow", simple_chart(t, [dict(y=r.mdot_f, name="Fuel", color="#d9822b", unit="kg/s"),
                                             dict(y=r.mdot_ox, name="Liquid oxygen", color="#4aa3df", unit="kg/s"),
                                             dict(y=r.mdot_out, name="Out through the nozzle", color="#475569",
                                                  dash="dot", unit="kg/s")],
                                         "How fast propellant flows", "Mass flow (kg/s)"),
         "At steady state, mass in = mass out. During start-up more goes in than out: that difference is the "
         "chamber filling up."),
        ("Mixture ratio", simple_chart(t, [dict(y=r.of_in, name="Injected O/F", color=COLORS[2]),
                                           dict(y=r.of_c, name="In the chamber", color=COLORS[2], dash="dot")],
                                       "Oxygen-to-fuel mixture ratio", "O/F (kg oxygen per kg fuel)"),
         "The mixture sets the flame temperature and the exhaust's molecular weight, and so the Isp."),
        ("Temperatures", simple_chart(t, [dict(y=r.T_c, name="Chamber gas", color=COLORS[1], unit="K", digits=0),
                                          dict(y=r.T_wg_max, name="Hottest wall", color="#8e44ad", unit="K", digits=0),
                                          dict(y=r.T_fuel_inj, name="Fuel at injector", color="#d9822b", unit="K",
                                               digits=0)],
                                      "Gas, wall and fuel temperatures", "Temperature (K)",
                                      hlines=[(c.jacket.T_wall_limit, f"wall limit {c.jacket.T_wall_limit:.0f} K",
                                               "#8e44ad")]),
         "The gas is over 3000 K but the cooled wall stays far cooler: the fuel in the jacket carries the heat away."),
        ("Tanks", simple_chart(t, [dict(y=r.m_ft, name="Fuel tank", color="#d9822b", unit="kg", digits=1),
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
        ("Chamber pressure", simple_chart(t, [dict(y=r.p_c / 1e5, name="Chamber pressure", color=COLORS[0], unit="bar",
                                                   digits=2)],
                                          "Chamber pressure over the run", "Pressure (bar)"),
         "The chamber is a storage volume: it fills until mass out through the nozzle equals mass in."),
        ("Thrust", simple_chart(t, [dict(y=r.thrust / 1e3, name="Thrust", color=COLORS[1], unit="kN", digits=3)],
                                "Thrust over the run", "Thrust (kN)"),
         "Thrust tracks chamber pressure."),
        ("Efficiency (Isp)", simple_chart(t[burn], [dict(y=r.isp[burn], name="Isp", color=COLORS[0], unit="s",
                                                         digits=1)],
                                          "Specific impulse", "Isp (s)"),
         "Isp depends mostly on the gas (temperature and molecular weight) and on how well the nozzle is matched "
         "to the outside pressure."),
        ("Mass flow", simple_chart(t, [dict(y=r.mdot_in, name="Into the chamber", color=COLORS[2], unit="kg/s",
                                            digits=3),
                                       dict(y=r.mdot_out, name="Out through the nozzle", color="#475569", dash="dot",
                                            unit="kg/s", digits=3)],
                                   "Mass flowing in and out", "Mass flow (kg/s)"),
         "Where the two lines differ, the chamber is filling (in > out) or emptying (out > in)."),
        ("Chamber temperature", simple_chart(t, [dict(y=r.T_c, name="Chamber gas", color=COLORS[1], unit="K",
                                                      digits=0)],
                                             "Chamber gas temperature", "Temperature (K)"),
         "In a blowdown the tank gas cools as it expands, so the chamber temperature drifts down too."),
    ]
    if r.config.feed_mode == "blowdown":
        tabs.append(("Tank", simple_chart(t, [dict(y=r.p_t / 1e5, name="Tank pressure", color=COLORS[4], unit="bar",
                                                   digits=1)],
                                          "Gas tank pressure", "Pressure (bar)"),
                     "A blowdown tank has no steady state: its pressure falls for the whole burn."))
    for _, fig, _ in tabs:
        _shade_burn(fig, r)
    return tabs


def time_history(results: list[SimResult], labels: list[str] | None = None, t_marker=None):
    labels = labels or [f"Run {i+1}" for i in range(len(results))]
    fig = make_subplots(rows=2, cols=2, shared_xaxes=True, vertical_spacing=0.12,
                        subplot_titles=("Chamber pressure [bar]", "Chamber temperature [K]",
                                        "Mass flow [kg/s]", "Thrust [N]"))
    for i, (r, lab) in enumerate(zip(results, labels)):
        c = COLORS[i % len(COLORS)]
        kw = dict(legendgroup=lab, line=dict(color=c))
        fig.add_trace(go.Scatter(x=r.t, y=r.p_c / 1e5, name=lab, **kw), 1, 1)
        fig.add_trace(go.Scatter(x=r.t, y=r.T_c, name=lab, showlegend=False, **kw), 1, 2)
        fig.add_trace(go.Scatter(x=r.t, y=r.mdot_out, name=lab + " out", showlegend=False, **kw), 2, 1)
        fig.add_trace(go.Scatter(x=r.t, y=r.mdot_in, name=lab + " in", showlegend=False,
                                 legendgroup=lab, line=dict(color=c, dash="dot")), 2, 1)
        fig.add_trace(go.Scatter(x=r.t, y=r.thrust, name=lab, showlegend=False, **kw), 2, 2)
    if t_marker is not None:
        for row in (1, 2):
            for col in (1, 2):
                fig.add_vline(x=t_marker, line=dict(color="gray", dash="dash"), row=row, col=col)
    fig.update_xaxes(title_text="t [s]", row=2)
    fig.update_layout(height=520, margin=dict(l=40, r=20, t=40, b=40))
    return fig


def comparison_history(results, labels):
    """Comparison Mode: six time histories (pressure, temperature, mass, thrust, work rate) for any mix of runs."""
    from core.performance import jet_power, propellant_used
    fig = make_subplots(rows=3, cols=2, shared_xaxes=True, vertical_spacing=0.09, horizontal_spacing=0.08,
                        subplot_titles=("Chamber pressure [bar]", "Chamber temperature [K]",
                                        "Gas mass in chamber [g]", "Propellant used [kg]",
                                        "Thrust [kN]", "Jet kinetic power (work output rate) [MW]"))
    for i, (r, lab) in enumerate(zip(results, labels)):
        kw = dict(legendgroup=lab, line=dict(color=COLORS[i % len(COLORS)]))
        panels = [(r.p_c / 1e5, 1, 1), (r.T_c, 1, 2), (r.m_c * 1000, 2, 1), (propellant_used(r), 2, 2),
                  (r.thrust / 1e3, 3, 1), (jet_power(r) / 1e6, 3, 2)]
        for j, (y, row, col) in enumerate(panels):
            fig.add_trace(go.Scatter(x=r.t, y=y, name=lab, showlegend=j == 0, **kw), row, col)
    fig.update_xaxes(title_text="t [s]", row=3)
    fig.update_layout(height=720, margin=dict(l=40, r=20, t=40, b=40), legend=dict(orientation="h", y=-0.08))
    return fig


def energy_comparison(rows, labels):
    """Comparison Mode: where the energy went over each whole run (grouped bars, one colour per run)."""
    items = [("Enthalpy into nozzle", "Enthalpy into nozzle [MJ]"),
             ("Jet kinetic energy (work output)", "Jet kinetic energy (work output) [MJ]"),
             ("Pump work in", "Pump work [MJ]"),
             ("Heat recycled by jacket", "Heat recycled by cooling jacket [MJ]")]
    fig = go.Figure()
    for i, (row, lab) in enumerate(zip(rows, labels)):
        vals = [row.get(key) or 0.0 for _, key in items]
        fig.add_trace(go.Bar(name=lab, x=[n for n, _ in items], y=vals, marker_color=COLORS[i % len(COLORS)],
                             text=[f"{v:.2f}" for v in vals], textposition="outside"))
    fig.update_layout(barmode="group", height=340, yaxis_title="Energy over the run [MJ]",
                      margin=dict(l=40, r=20, t=20, b=40), legend=dict(orientation="h", y=1.12))
    return fig


def steady_vs_transient(r, sp):
    """Transient chamber pressure and thrust with the steady-flow prediction drawn as dashed lines."""
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.1,
                        subplot_titles=("Chamber pressure [bar]", "Thrust [kN]"))
    for col, (y, ss, name) in enumerate(((r.p_c / 1e5, sp["p_c"] / 1e5, "p_c"),
                                         (r.thrust / 1e3, sp["thrust"] / 1e3, "thrust")), start=1):
        fig.add_trace(go.Scatter(x=r.t, y=y, name="transient (ODE)", showlegend=col == 1,
                                 legendgroup="tr", line=dict(color=COLORS[0])), 1, col)
        fig.add_trace(go.Scatter(x=[r.config.valve_open_time, r.config.valve_close_time], y=[ss, ss],
                                 name="steady-flow prediction", showlegend=col == 1, legendgroup="ss", mode="lines",
                                 line=dict(color=COLORS[1], dash="dash")), 1, col)
    fig.update_xaxes(title_text="t [s]")
    fig.update_layout(height=320, margin=dict(l=40, r=20, t=40, b=40), legend=dict(orientation="h", y=1.18))
    return fig


def basic_energy_bars(eb):
    """Basic Lab energy balance over the whole run (chamber first law), in kJ."""
    names = ["Enthalpy into chamber", "Enthalpy into nozzle", "→ jet kinetic energy (work output)",
             "→ leaves as hot exhaust", "Heat lost through wall", "Change in chamber energy ΔU"]
    keys = ["Enthalpy into chamber", "Enthalpy into nozzle", "Jet kinetic energy (work output)",
            "Leaves as hot exhaust", "Heat lost through wall", "Change in chamber energy ΔU"]
    vals = [eb[k] for k in keys]
    big = max(abs(v) for v in vals) or 1.0
    unit, f = ("MJ", 1e-3) if big >= 1e4 else ("kJ", 1.0)
    vals = [v * f for v in vals]
    fig = go.Figure(go.Bar(x=vals, y=names, orientation="h",
                           marker_color=["#555", "#888", COLORS[0], COLORS[1], "#8e44ad", COLORS[2]],
                           text=[f"{v:.3g} {unit}" for v in vals], textposition="auto"))
    fig.update_layout(height=300, margin=dict(l=10, r=20, t=10, b=30), xaxis_title=f"Energy over the run [{unit}]",
                      yaxis=dict(autorange="reversed"))
    return fig


def tank_history(r: SimResult):
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Tank pressure [bar]", "Tank mass [kg]"))
    fig.add_trace(go.Scatter(x=r.t, y=r.p_t / 1e5, name="p_tank"), 1, 1)
    fig.add_trace(go.Scatter(x=r.t, y=r.m_t, name="m_tank"), 1, 2)
    fig.update_layout(height=300, showlegend=False, margin=dict(l=40, r=20, t=40, b=40))
    return fig


def nozzle_distributions(profile):
    fig = make_subplots(rows=1, cols=3, subplot_titles=("Mach number", "p / p0", "T / T0"))
    x = [v * 1000 for v in profile["x"]]
    fig.add_trace(go.Scatter(x=x, y=profile["M"]), 1, 1)
    fig.add_trace(go.Scatter(x=x, y=profile["p_p0"]), 1, 2)
    fig.add_trace(go.Scatter(x=x, y=profile["T_T0"]), 1, 3)
    for c in (1, 2, 3):
        fig.add_vline(x=0, line=dict(color="gray", dash="dot"), row=1, col=c)
    fig.update_xaxes(title_text="x from throat [mm]")
    fig.update_layout(height=280, showlegend=False, margin=dict(l=40, r=20, t=40, b=40))
    return fig


# ==========================================================================
# Full-engine plots
# ==========================================================================
def engine_history(r, t_marker=None):
    """Six-panel time history for a FullEngineResult."""
    cfg = r.config
    fig = make_subplots(rows=2, cols=3, shared_xaxes=True, vertical_spacing=0.14, horizontal_spacing=0.07,
                        subplot_titles=("Chamber pressure [bar]", "Thrust [kN]", "Mass flow [kg/s]",
                                        "Mixture ratio O/F", "Temperatures [K]", "Tank mass [kg]"))
    L = lambda c, **k: dict(line=dict(color=c, **k))
    fig.add_trace(go.Scatter(x=r.t, y=r.p_c / 1e5, name="p_c", **L(COLORS[0])), 1, 1)
    fig.add_trace(go.Scatter(x=r.t, y=r.thrust / 1e3, name="thrust", **L(COLORS[1])), 1, 2)
    fig.add_trace(go.Scatter(x=r.t, y=r.mdot_f, name="fuel", **L("#d9822b")), 1, 3)
    fig.add_trace(go.Scatter(x=r.t, y=r.mdot_ox, name="LOX", **L("#4aa3df")), 1, 3)
    fig.add_trace(go.Scatter(x=r.t, y=r.mdot_out, name="nozzle", **L("#444", dash="dot")), 1, 3)
    fig.add_trace(go.Scatter(x=r.t, y=r.of_in, name="injected O/F", **L(COLORS[2])), 2, 1)
    fig.add_trace(go.Scatter(x=r.t, y=r.of_c, name="chamber O/F", **L(COLORS[2], dash="dot")), 2, 1)
    fig.add_trace(go.Scatter(x=r.t, y=r.T_c, name="chamber gas", **L(COLORS[1])), 2, 2)
    fig.add_trace(go.Scatter(x=r.t, y=r.T_wg_max, name="hottest wall", **L("#8e44ad")), 2, 2)
    fig.add_trace(go.Scatter(x=r.t, y=r.T_fuel_inj, name="fuel at injector", **L("#d9822b")), 2, 2)
    fig.add_hline(y=cfg.jacket.T_wall_limit, line=dict(color="#8e44ad", dash="dash"), row=2, col=2,
                  annotation_text="wall limit", annotation_font_size=10)
    fig.add_trace(go.Scatter(x=r.t, y=r.m_ft, name="fuel tank", **L("#d9822b")), 2, 3)
    fig.add_trace(go.Scatter(x=r.t, y=r.m_ot, name="LOX tank", **L("#4aa3df")), 2, 3)
    if t_marker is not None:
        for row in (1, 2):
            for col in (1, 2, 3):
                fig.add_vline(x=t_marker, line=dict(color="gray", dash="dash"), row=row, col=col)
    fig.update_xaxes(title_text="t [s]", row=2)
    fig.update_layout(height=560, margin=dict(l=40, r=20, t=40, b=40), legend=dict(orientation="h", y=-0.15))
    return fig


def jacket_profiles(js, jacket, fuel, cooled=True):
    """Axial distributions through the wall: temperatures and heat flux."""
    x = js.x * 1000
    title = "Wall and fuel temperatures [K]" + (f"   (gas at the wall: ~{js.T_aw.max():.0f} K)" if cooled else "")
    fig = make_subplots(rows=1, cols=2, subplot_titles=(title, "Wall heat flux [MW/m²]"))
    fig.add_trace(go.Scatter(x=x, y=js.T_wg, name="wall, gas side", line=dict(color="#8e44ad")), 1, 1)
    if cooled:
        fig.add_trace(go.Scatter(x=x, y=js.T_wc, name="wall, coolant side", line=dict(color="#17a398")), 1, 1)
        fig.add_trace(go.Scatter(x=x, y=js.T_cool, name="fuel in channels", line=dict(color="#2a6fdb")), 1, 1)
        fig.add_hline(y=fuel.T_limit, line=dict(color="#2a6fdb", dash="dash"), row=1, col=1,
                      annotation_text="fuel limit", annotation_font_size=10, annotation_position="bottom right")
    fig.add_hline(y=jacket.T_wall_limit, line=dict(color="#8e44ad", dash="dash"), row=1, col=1,
                  annotation_text="wall limit", annotation_font_size=10)
    fig.add_trace(go.Scatter(x=x, y=js.q / 1e6, name="heat flux", line=dict(color="#e4572e"), showlegend=False), 1, 2)
    for c in (1, 2):
        fig.add_vline(x=0, line=dict(color="gray", dash="dot"), row=1, col=c)
    fig.update_xaxes(title_text="x from throat [mm]   (fuel flows right → left)")
    fig.update_yaxes(rangemode="tozero", row=1, col=1)
    fig.update_layout(height=340, margin=dict(l=40, r=20, t=40, b=40), legend=dict(orientation="h", y=-0.3))
    return fig


def of_sweep(prop, p_c, pa, nozzle, of_now=None):
    """Isp and flame temperature versus mixture ratio at fixed chamber pressure."""
    from core.nozzle import solve_nozzle
    ofs = list(prop.of_grid)
    isp = [solve_nozzle(p_c, prop.flame_temperature(o), pa, prop.products(o), nozzle).isp for o in ofs]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=ofs, y=isp, name="Isp [s]", line=dict(color=COLORS[0])), secondary_y=False)
    fig.add_trace(go.Scatter(x=ofs, y=list(prop.T_grid), name="Flame T [K]", line=dict(color=COLORS[1], dash="dot")),
                  secondary_y=True)
    if of_now is not None:
        fig.add_vline(x=of_now, line=dict(color="gray", dash="dash"), annotation_text="you are here")
    fig.update_xaxes(title_text="Mixture ratio O/F")
    fig.update_yaxes(title_text="Isp [s]", secondary_y=False)
    fig.update_yaxes(title_text="Flame temperature [K]", secondary_y=True)
    fig.update_layout(height=320, margin=dict(l=40, r=20, t=30, b=40), legend=dict(orientation="h", y=1.15),
                      title_text=None)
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
    fig = go.Figure(go.Bar(x=vals, y=names, orientation="h", marker_color=["#555", COLORS[0], COLORS[1], "#8e44ad", "#17a398"],
                           text=[f"{v:.2f} MW" for v in vals], textposition="auto"))
    fig.update_layout(height=260, margin=dict(l=10, r=20, t=10, b=30), xaxis_title="Power [MW]",
                      yaxis=dict(autorange="reversed"))
    return fig


# ==========================================================================
# Climb, power cycle, sweeps
# ==========================================================================
def climb_history(r):
    """Altitude, back pressure vs exit pressure, and Isp during a climbing burn."""
    burn = r.mdot_out > 0
    fig = make_subplots(rows=1, cols=3, horizontal_spacing=0.08,
                        subplot_titles=("Altitude [km]", "Exit vs ambient pressure [bar]", "Isp [s]"))
    fig.add_trace(go.Scatter(x=r.t, y=r.altitude / 1000, name="altitude", line=dict(color=COLORS[2])), 1, 1)
    fig.add_trace(go.Scatter(x=r.t, y=r.pa / 1e5, name="ambient pa", line=dict(color="#94a3b8")), 1, 2)
    fig.add_trace(go.Scatter(x=r.t[burn], y=r.pe[burn] / 1e5, name="nozzle exit pe", line=dict(color=COLORS[1])), 1, 2)
    fig.add_trace(go.Scatter(x=r.t, y=0.4 * r.pa / 1e5, name="separation line 0.4·pa",
                             line=dict(color="#94a3b8", dash="dot")), 1, 2)
    fig.add_trace(go.Scatter(x=r.t[burn], y=r.isp[burn], name="Isp", line=dict(color=COLORS[0])), 1, 3)
    fig.update_yaxes(type="log", row=1, col=2)
    fig.update_xaxes(title_text="t [s]")
    fig.update_layout(height=320, margin=dict(l=40, r=20, t=40, b=40), legend=dict(orientation="h", y=-0.25))
    return fig


def power_balance_history(r):
    """Pump shaft power vs turbine power (and GG flow) over the run."""
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.1,
                        subplot_titles=("Shaft power [kW]", "Gas-generator flow [kg/s]"
                                        if r.config.turbopump.cycle == "gas_generator" else "Isp [s]"))
    fig.add_trace(go.Scatter(x=r.t, y=r.pump_power / 1e3, name="pumps need", line=dict(color="#17a398")), 1, 1)
    fig.add_trace(go.Scatter(x=r.t, y=r.turbine_power / 1e3, name="turbine gives",
                             line=dict(color=COLORS[1], dash="dash")), 1, 1)
    if r.config.turbopump.cycle == "gas_generator":
        fig.add_trace(go.Scatter(x=r.t, y=r.mdot_gg, name="GG flow", line=dict(color="#8e44ad")), 1, 2)
    else:
        b = r.mdot_out > 0
        fig.add_trace(go.Scatter(x=r.t[b], y=r.isp[b], name="Isp", line=dict(color=COLORS[0])), 1, 2)
    fig.update_xaxes(title_text="t [s]")
    fig.update_layout(height=300, margin=dict(l=40, r=20, t=40, b=40), legend=dict(orientation="h", y=-0.3))
    return fig


def sweep_figure(rows, param, metrics, limits=None):
    """Small multiples: each chosen metric against the swept parameter."""
    import math
    n = len(metrics)
    cols = 2 if n > 1 else 1
    nrows = math.ceil(n / cols)
    fig = make_subplots(rows=nrows, cols=cols, subplot_titles=metrics, vertical_spacing=0.32 / max(nrows, 1),
                        horizontal_spacing=0.1)
    x = [r[param] for r in rows]
    limits = limits or {}
    for i, m in enumerate(metrics):
        row, col = i // cols + 1, i % cols + 1
        fig.add_trace(go.Scatter(x=x, y=[r.get(m) for r in rows], mode="lines+markers", name=m,
                                 line=dict(color=COLORS[0]), marker=dict(size=5), showlegend=False), row, col)
        if m in limits:
            fig.add_hline(y=limits[m][0], line=dict(color="#8e44ad", dash="dash"), row=row, col=col,
                          annotation_text=limits[m][1], annotation_font_size=10)
    fig.update_xaxes(title_text=param, row=nrows)
    fig.update_layout(height=max(300, 260 * nrows), margin=dict(l=40, r=20, t=40, b=50))
    return fig


# ==========================================================================
# Investigations Lab (data from core/investigations.py)
# ==========================================================================
def _sub(rows, cols, titles, **kw):
    return make_subplots(rows=rows, cols=cols, subplot_titles=titles, **kw)


def inv_mixture_figure(d):
    fig = _sub(1, 2, ("Isp and flame temperature vs O/F (fixed p_c)", "LOX mixing-valve sweep (whole engine)"),
               specs=[[{"secondary_y": True}, {"secondary_y": True}]], horizontal_spacing=0.14)
    m = d["map"]
    fig.add_trace(go.Scatter(x=[r["of"] for r in m], y=[r["isp"] for r in m], name="Isp vs O/F (fixed p_c)",
                             line=dict(color=COLORS[0])), 1, 1)
    fig.add_trace(go.Scatter(x=[r["of"] for r in m], y=[r["T_flame"] for r in m], name="Flame T vs O/F",
                             line=dict(color=COLORS[1], dash="dot")), 1, 1, secondary_y=True)
    fig.add_vline(x=d["best_isp_of"], line=dict(color=COLORS[0], dash="dash"), row=1, col=1,
                  annotation_text="best Isp", annotation_font_size=10)
    fig.add_vline(x=d["peak_T_of"], line=dict(color=COLORS[1], dash="dash"), row=1, col=1,
                  annotation_text="peak T", annotation_font_size=10, annotation_position="bottom right")
    v = d["valve_sweep"]
    ofs = [r["of"] for r in v]
    fig.add_trace(go.Scatter(x=[r["ox_valve_pct"] for r in v], y=[r["isp"] for r in v],
                             name="Isp (LOX valve sweep)", mode="lines+markers", line=dict(color=COLORS[0]),
                             customdata=ofs,
                             hovertemplate="valve %{x}% · O/F %{customdata:.2f} · Isp %{y:.1f} s<extra></extra>"), 1, 2)
    fig.add_trace(go.Scatter(x=[r["ox_valve_pct"] for r in v], y=[r["Twg_max"] for r in v],
                             name="Hottest wall (LOX valve sweep)", mode="lines+markers", line=dict(color="#8e44ad"),
                             customdata=ofs,
                             hovertemplate="valve %{x}% · O/F %{customdata:.2f} · wall %{y:.0f} K<extra></extra>"),
                  1, 2, secondary_y=True)
    last = v[-1]
    fig.add_annotation(
        x=last["ox_valve_pct"], y=last["isp"], row=1, col=2, secondary_y=False,
        text=f"O/F {last['of']:.2f} at full open; best Isp needs O/F {d['best_isp_of']:.2f} (not reachable)",
        showarrow=True, arrowhead=2, ax=-90, ay=36, font=dict(size=10.5), bgcolor="rgba(255,255,255,0.85)")
    fig.update_xaxes(title_text="O/F", row=1, col=1)
    fig.update_xaxes(title_text="LOX valve opening [%]", row=1, col=2)
    for col, (t1, c1, t2, c2) in ((1, ("Isp [s]", COLORS[0], "Flame temperature [K]", COLORS[1])),
                                  (2, ("Isp [s]", COLORS[0], "Hottest wall [K]", "#8e44ad"))):
        fig.update_yaxes(title_text=t1, title_font=dict(color=c1), tickfont=dict(color=c1),
                         row=1, col=col, secondary_y=False)
        fig.update_yaxes(title_text=t2, title_font=dict(color=c2), tickfont=dict(color=c2),
                         row=1, col=col, secondary_y=True)
    fig.update_layout(height=420, margin=dict(l=50, r=50, t=40, b=50), legend=dict(orientation="h", y=-0.2))
    return fig


def inv_cooling_figure(rows):
    props = list(dict.fromkeys(r["propellant"] for r in rows))
    fig = _sub(1, 3, ("Hottest gas-side wall temperature [K]", "Fuel temperature at injector [K]", "Isp [s]"),
               horizontal_spacing=0.08)
    for cool, col in (("regen", COLORS[2]), ("none", COLORS[1])):
        rr = {r["propellant"]: r for r in rows if r["cooling"] == cool}
        name = "regenerative jacket" if cool == "regen" else "bare wall"
        fig.add_trace(go.Bar(x=props, y=[rr[p]["Twg_max"] for p in props], name=name, marker_color=col,
                             text=[f"{rr[p]['Twg_max']:.0f} K" for p in props], textposition="outside",
                             cliponaxis=False), 1, 1)
        fig.add_trace(go.Bar(x=props, y=[rr[p]["T_fuel_out"] for p in props], name=name, marker_color=col,
                             text=[f"{rr[p]['T_fuel_out']:.0f} K" for p in props], textposition="outside",
                             cliponaxis=False, showlegend=False), 1, 2)
        fig.add_trace(go.Bar(x=props, y=[rr[p]["isp"] for p in props], name=name, marker_color=col,
                             text=[f"{rr[p]['isp']:.1f} s" for p in props], textposition="outside",
                             cliponaxis=False, showlegend=False), 1, 3)
    wlim = rows[0]["wall_limit"]
    fig.add_hline(y=wlim, line=dict(color="#8e44ad", dash="dash"), row=1, col=1,
                  annotation_text=f"Copper limit {wlim:.0f} K", annotation_font_size=10)
    fig.update_yaxes(title_text="Hottest wall [K]", row=1, col=1)
    fig.update_yaxes(title_text="Fuel at injector [K]", row=1, col=2)
    fig.update_yaxes(title_text="Isp [s]", row=1, col=3)
    fig.update_layout(barmode="group", height=390, margin=dict(l=40, r=20, t=55, b=40),
                      legend=dict(orientation="h", y=-0.2))
    return fig


def inv_channels_figure(d):
    import math
    from core.cooling import CoolingJacket
    fig = _sub(2, 3, ("Count → hottest wall [K]", "Count → jacket Δp [bar]", "Count → pump power [kW]",
                      "Height → hottest wall [K]", "Height → jacket Δp [bar]", "Height → pump power [kW]"),
               vertical_spacing=0.18, horizontal_spacing=0.08)
    jk = CoolingJacket()
    n_max = math.floor(math.pi * (0.062 + 2.0 * jk.wall_thickness) / (jk.channel_width + 5e-4))
    for row, rows, key, lab in ((1, d["count"], "n_channels", "Number of channels"),
                                (2, d["height"], "h_mm", "Channel height [mm]")):
        x = [r[key] for r in rows]
        for col, (k, c, yt) in enumerate((("Twg_max", "#8e44ad", "Hottest wall [K]"),
                                          ("dp_jacket_bar", COLORS[0], "Jacket Δp [bar]"),
                                          ("pump_kW", "#17a398", "Pump power [kW]")), 1):
            fig.add_trace(go.Scatter(x=x, y=[r[k] for r in rows], mode="lines+markers", line=dict(color=c),
                                     showlegend=False), row, col)
            fig.update_xaxes(title_text=lab, row=row, col=col)
            fig.update_yaxes(title_text=yt, row=row, col=col)
        wlim = rows[0]["wall_limit"]
        fig.add_hline(y=wlim, line=dict(color="#8e44ad", dash="dash"), row=row, col=1,
                      annotation_text=f"{wlim:.0f} K limit", annotation_font_size=10,
                      annotation_position="top left")
        opt = min(rows, key=lambda r: r["Twg_max"])
        fig.add_trace(go.Scatter(x=[opt[key]], y=[opt["Twg_max"]], mode="markers",
                                 marker=dict(symbol="star", size=12, color="#e4572e",
                                             line=dict(color="#222", width=1)),
                                 name="optimum", showlegend=False,
                                 hovertemplate=f"optimum: {opt[key]:g}, {opt['Twg_max']:.0f} K<extra></extra>"),
                      row, col=1)
        fig.add_annotation(x=opt[key], y=opt["Twg_max"], text=f"optimum ({opt[key]:g}, {opt['Twg_max']:.0f} K)",
                           showarrow=True, arrowhead=2, ax=-35 if row == 1 else 45, ay=-26,
                           font=dict(size=10), row=row, col=1)
    fig.add_vline(x=n_max, line=dict(color="#e4572e", dash="dot"), row=1, col=1,
                  annotation_text="channels stop fitting", annotation_font_size=10,
                  annotation_position="top left")
    fig.update_xaxes(range=[min(r["n_channels"] for r in d["count"]) - 3, n_max + 5], row=1, col=1)
    fig.update_layout(height=580, margin=dict(l=40, r=20, t=40, b=40))
    return fig


def inv_expansion_figure(d):
    fig = _sub(1, 2, ("Isp [s] vs expansion ratio", "Thrust [kN] vs expansion ratio"), horizontal_spacing=0.1)
    alts = list(dict.fromkeys(r["alt"] for r in d["rows"]))
    best = d["best"]
    for i, a in enumerate(alts):
        rr = [r for r in d["rows"] if r["alt"] == a]
        c = COLORS[i % len(COLORS)]
        regs = [r["regime"] for r in rr]
        fig.add_trace(go.Scatter(x=[r["eps"] for r in rr], y=[r["isp"] for r in rr], name=a, mode="lines+markers",
                                 line=dict(color=c),
                                 marker=dict(symbol=["x" if r["separation_risk"] else "circle" for r in rr], size=7),
                                 customdata=regs,
                                 hovertemplate=f"{a} · ε=%{{x}} · Isp=%{{y:.1f}} s · %{{customdata}}<extra></extra>"),
                      1, 1)
        fig.add_trace(go.Scatter(x=[r["eps"] for r in rr], y=[r["thrust_kN"] for r in rr], name=a, showlegend=False,
                                 mode="lines", line=dict(color=c), customdata=regs,
                                 hovertemplate=f"{a} · ε=%{{x}} · Thrust=%{{y:.2f}} kN · %{{customdata}}<extra></extra>"),
                      1, 2)
        if a in best and best[a]["pa_bar"] > 0:
            b = best[a]
            fig.add_trace(go.Scatter(x=[b["eps"]], y=[b["isp"]], mode="markers",
                                     marker=dict(symbol="circle", size=11, color=c,
                                                 line=dict(color="#111", width=1.2)),
                                     showlegend=False,
                                     hovertemplate=f"{a} best: ε={b['eps']} · {b['isp']:.1f} s<extra></extra>"),
                          1, 1)
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers",
                             marker=dict(symbol="x", size=8, color="#333"),
                             name="✕ = flow separation risk (p_e < 0.4 p_a)"), 1, 1)
    fig.update_xaxes(type="log", title_text="Ae/At")
    fig.update_yaxes(title_text="Isp [s]", range=[200, 365], row=1, col=1)
    fig.update_yaxes(title_text="Thrust [kN]", row=1, col=2)
    fig.add_annotation(x=0.98, y=0.04, xref="x domain", yref="y domain", row=1, col=1,
                       text="sea-level points with ε ≥ 40 are below the axis (shock inside the nozzle)",
                       showarrow=False, font=dict(size=9.5, color="#555"), xanchor="right", yanchor="bottom",
                       bgcolor="rgba(255,255,255,0.85)")
    fig.update_layout(height=410, margin=dict(l=45, r=20, t=40, b=50), legend=dict(orientation="h", y=-0.2))
    return fig


def inv_lstar_figure(rows):
    fig = go.Figure()
    x = [r["L_star"] for r in rows]
    ratios = [r["t90_ms"] / r["t90_theory_ms"] for r in rows]
    mean_r = sum(ratios) / len(ratios)
    fig.add_trace(go.Scatter(x=x, y=[r["t90_ms"] for r in rows], name="simulated rise time to 90% p_c",
                             mode="lines+markers", line=dict(color=COLORS[0])))
    fig.add_trace(go.Scatter(x=x, y=[r["t90_theory_ms"] for r in rows], name="first-order theory τ·ln(...)",
                             line=dict(color="#94a3b8", dash="dash")))
    fig.add_trace(go.Scatter(x=x, y=[r["t90_theory_ms"] * mean_r for r in rows],
                             name=f"first-order estimate × {mean_r:.2f}",
                             line=dict(color=COLORS[2], dash="dashdot", width=2.5)))
    fig.add_trace(go.Scatter(x=x, y=[r["tau_ms"] for r in rows], name="time constant τ (reference)",
                             line=dict(color="#999", dash="dot", width=1.3)))
    mid = rows[len(rows) // 2]
    fig.add_annotation(x=mid["L_star"], y=mid["t90_ms"],
                       text=f"simulated = {mean_r:.2f} × estimate at every L*",
                       showarrow=True, arrowhead=2, ax=30, ay=-35, font=dict(size=10.5),
                       bgcolor="rgba(255,255,255,0.85)")
    fig.update_xaxes(rangemode="tozero")
    fig.update_yaxes(rangemode="tozero")
    fig.update_layout(height=380, margin=dict(l=40, r=20, t=30, b=40), xaxis_title="L* [m]",
                      yaxis_title="time [ms]", legend=dict(orientation="h", y=-0.2))
    return fig


def engine_energy_bars(eb):
    """Full Engine energy over the whole run, in MJ."""
    keys = ["Enthalpy into chamber", "Enthalpy into nozzle", "Jet kinetic energy (work output)",
            "Leaves as hot exhaust", "Heat recycled wall → fuel", "Pump work"]
    names = ["Enthalpy into chamber (incl. jacket heat)", "Enthalpy into nozzle", "→ jet kinetic energy (work output)",
             "→ leaves as hot exhaust", "Heat recycled wall → fuel", "Pump work"]
    colors = ["#555", "#888", COLORS[0], COLORS[1], "#8e44ad", "#17a398"]
    if "Turbine work" in eb:
        keys.append("Turbine work"); names.append("Turbine work"); colors.append(COLORS[3])
    vals = [eb[k] for k in keys]
    fig = go.Figure(go.Bar(x=vals, y=names, orientation="h", marker_color=colors,
                           text=[f"{v:.3g} MJ" for v in vals], textposition="auto"))
    fig.update_layout(height=320, margin=dict(l=10, r=20, t=10, b=30),
                      xaxis_title="Energy over the run [MJ] (log scale: pump work is tiny next to the gas enthalpy)",
                      xaxis_type="log", yaxis=dict(autorange="reversed"))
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
        fig.add_trace(go.Bar(y=list(lines), x=vals, name=seg, orientation="h", marker_color=colors[seg],
                             text=[f"{v:.1f}" if v >= 1.5 else "" for v in vals], textposition="inside",
                             hovertemplate="%{x:.1f} bar<extra>" + seg + "</extra>"))
    fig.update_layout(barmode="stack", title="Where the pump pressure goes (bar)", height=300, hovermode="closest",
                      xaxis_title="Pressure (bar): bar length = pump discharge pressure")
    return fig


def jacket_cross_section(cfg):
    """Cut through the engine at the throat: hot gas, copper liner and the cooling channels."""
    j = cfg.jacket
    rt = cfg.nozzle.throat_diameter / 2 * 1000            # mm
    tw, w, h = j.wall_thickness * 1000, j.channel_width * 1000, j.channel_height * 1000
    r1, r2 = rt + tw, rt + tw + h
    fig = go.Figure()
    th = np.linspace(0, 2 * np.pi, 200)
    fig.add_trace(go.Scatter(x=rt * np.cos(th), y=rt * np.sin(th), fill="toself", fillcolor="#fb923c",
                             line=dict(color="#ea580c"), name="hot gas", hoverinfo="name"))
    ring_x = np.concatenate([r2 * 1.06 * np.cos(th), rt * np.cos(th[::-1])])
    ring_y = np.concatenate([r2 * 1.06 * np.sin(th), rt * np.sin(th[::-1])])
    fig.add_trace(go.Scatter(x=ring_x, y=ring_y, fill="toself", fillcolor="#b45309", line=dict(width=0),
                             name=f"{j.material} liner + ribs", hoverinfo="name"))
    xs, ys = [], []
    for i in range(j.n_channels):
        a = 2 * np.pi * i / j.n_channels
        half = (w / 2) / r1
        corners = [(r1, a - half), (r2, a - (w / 2) / r2), (r2, a + (w / 2) / r2), (r1, a + half), (r1, a - half)]
        xs += [r * np.cos(t) for r, t in corners] + [None]
        ys += [r * np.sin(t) for r, t in corners] + [None]
    fig.add_trace(go.Scatter(x=xs, y=ys, fill="toself", fillcolor="#38bdf8", line=dict(color="#0284c7", width=0.5),
                             name=f"{j.n_channels} coolant channels", hoverinfo="name"))
    lim = r2 * 1.15
    fig.update_layout(title=f"Cross-section at the throat ({j.n_channels} channels, {w:.1f} × {h:.1f} mm, "
                            f"wall {tw:.1f} mm)", height=380, hovermode="closest",
                      xaxis=dict(range=[-lim, lim], scaleanchor="y", title="mm"), yaxis=dict(range=[-lim, lim],
                                                                                         title="mm"),
                      legend=dict(orientation="h", y=-0.15))
    return fig


def isp_vs_altitude(rows):
    """Isp and thrust of one engine at increasing altitude, coloured by nozzle regime."""
    h = [r["h_km"] for r in rows]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=h, y=[r["isp"] for r in rows], name="Isp (s)", mode="lines+markers",
                             line=dict(color=COLORS[0], width=3),
                             customdata=[r["regime"] for r in rows],
                             hovertemplate="%{x:.0f} km · Isp %{y:.0f} s<br>%{customdata}<extra></extra>"))
    fig.add_trace(go.Scatter(x=h, y=[r["thrust"] for r in rows], name="Thrust (kN)", mode="lines",
                             line=dict(color=COLORS[1], width=2, dash="dot"),
                             hovertemplate="%{y:.2f} kN<extra>thrust</extra>"), secondary_y=True)
    ideal = [r["h_km"] for r in rows if r["regime"].startswith("Ideally")]
    if ideal:
        fig.add_vline(x=ideal[0], line=dict(color="#16a34a", dash="dash"), annotation_text="ideally expanded",
                      annotation_font=dict(color="#16a34a"))
    fig.update_layout(title="The same nozzle at different altitudes", height=340, hovermode="x unified",
                      xaxis_title="Altitude (km)")
    fig.update_yaxes(title_text="Isp (s)", secondary_y=False)
    fig.update_yaxes(title_text="Thrust (kN)", secondary_y=True)
    return fig
