"""Plotly figures: time histories, nozzle axial distributions, comparison overlays."""
from __future__ import annotations
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from core.transient import SimResult

COLORS = ["#2a6fdb", "#e4572e", "#17a398", "#f3a712", "#8e44ad"]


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
