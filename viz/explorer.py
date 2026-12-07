"""
Engine Explorer figures.

section_view  : a 2-D cut through the middle of the engine, laid out like the 3-D model (flow left -> right):
                tanks, pumps, turbine, valves, injector, chamber, nozzle with its wall, liner and cooling channels,
                and the plume. The gas is coloured by Mach number. The selected part is drawn in full colour and the
                rest faded; every part carries an invisible click target (customdata = part name) so the app can
                select a part by clicking it.
part_diagram  : one explanatory sketch per part (control volume, thermal-resistance circuit, pressure staircase,
                shaft power balance ...) filled in with the run's own numbers.
"""
from __future__ import annotations

import math

import numpy as np
import plotly.graph_objects as go

from core.cooling import chamber_length
from core.nozzle import engine_contour, nozzle_profile

ORANGE, BLUE, FUEL, LOX = "#f59e0b", "#0ea5e9", "#d9822b", "#4aa3df"
COPPER, STEEL, COOL = "#b87333", "#94a3b8", "#38bdf8"
INK = "#0f172a"
FADE = 0.25

PARTS = ["Propellant tanks", "Pumps", "Valves & injector", "Cooling jacket", "Combustion chamber", "Nozzle",
         "Turbopump", "Exhaust & atmosphere"]


# ==========================================================================================
# The section view
# ==========================================================================================
def _poly(fig, xs, ys, fill, line=None, op=1.0, name="", width=1.0, hover=False):
    fig.add_trace(go.Scatter(x=xs, y=ys, fill="toself", fillcolor=fill, opacity=op, mode="lines",
                             line=dict(color=line or fill, width=width), name=name,
                             hoverinfo="skip" if not hover else "name", showlegend=False))


def section_view(res, k, selected, height=470):
    c = res.config
    full = getattr(res, "kind", "") == "full"
    geom = c.nozzle
    Lc = chamber_length(geom, c.chamber_volume)
    gas = res.gases[k] if full else c.gas
    prof = nozzle_profile(res.p_c[k], res.T_c[k], res.pa[k], gas, geom, n=220, chamber_length=Lc)
    x = np.array(prof["x"]) * 1000.0                    # mm, throat at 0
    r = np.array(prof["r"]) * 1000.0
    M = np.array(prof["M"])
    rt, rc, re = geom.throat_diameter * 500.0, r[0], r[-1]
    x_inj, x_exit = x[0], x[-1]
    x_conv = float(x[np.argmax(r < rc * 0.995)]) if np.any(r < rc * 0.995) else 0.5 * x_inj
    regen = full and c.cooling == "regen"
    # wall layers are drawn thicker than true scale so they can be seen and clicked
    liner = max(0.16 * rt, 3.0)
    chan = max(0.28 * rt, 5.0) if regen else 0.0
    close = max(0.10 * rt, 2.0) if regen else 0.0
    r_out = r + liner + chan + close

    def op(part):
        return 1.0 if selected in (None, part) else FADE

    fig = go.Figure()

    # ---- hot gas, coloured by Mach (chamber part and nozzle part can be highlighted separately)
    ny = 90
    yy = np.linspace(-rc, rc, ny) if rc >= re else np.linspace(-re, re, ny)
    Mmax = max(3.0, float(M.max()))
    for part, mask in (("Combustion chamber", x <= x_conv), ("Nozzle", x >= x_conv)):
        xs = x[mask]
        Z = np.where(np.abs(yy)[:, None] <= r[mask][None, :], M[mask][None, :], np.nan)
        fig.add_trace(go.Heatmap(x=xs, y=yy, z=Z, colorscale="Turbo", zmin=0, zmax=Mmax, opacity=op(part),
                                 showscale=part == "Nozzle", hoverinfo="skip",
                                 colorbar=dict(title=dict(text="Mach", side="top"), len=0.55, thickness=12, x=1.0)))

    # ---- walls: liner (copper), coolant channels (blue), closeout (steel); top and bottom halves
    wall_op = op("Cooling jacket") if selected == "Cooling jacket" else max(op("Combustion chamber"), op("Nozzle"))
    for sgn in (1, -1):
        _poly(fig, np.r_[x, x[::-1]], sgn * np.r_[r, (r + liner)[::-1]], COPPER, "#7c4a1e", wall_op, "liner")
        if regen:
            _poly(fig, np.r_[x, x[::-1]], sgn * np.r_[r + liner, (r + liner + chan)[::-1]], COOL, "#0284c7",
                  op("Cooling jacket"), "coolant channels")
            _poly(fig, np.r_[x, x[::-1]], sgn * np.r_[r + liner + chan, r_out[::-1]], STEEL, "#64748b",
                  max(op("Cooling jacket"), wall_op * 0.8), "closeout")

    # ---- injector plate
    t_inj = max(0.12 * rc, 3.0)
    _poly(fig, [x_inj - t_inj, x_inj, x_inj, x_inj - t_inj], [-r_out[0], -r_out[0], r_out[0], r_out[0]],
          "#475569", "#1e293b", op("Valves & injector"), "injector")

    # ---- plume
    pe, pa = res.pe[k], res.pa[k]
    kf = 1.6 if pa <= 0 else float(np.clip(0.9 * math.log(max(pe, 1.0) / pa), -0.45, 1.6))
    s = np.linspace(0, 1, 40)
    Lp = re * 4.5 * (1.0 if res.mdot_out[k] > 0 else 0.05)
    rp = re * (1 + 2 * kf * s) * (1 - s) ** 0.8
    _poly(fig, np.r_[x_exit + s * Lp, (x_exit + s * Lp)[::-1]], np.r_[rp, -rp[::-1]], "rgba(251,146,60,0.55)",
          "rgba(251,146,60,0.9)", op("Exhaust & atmosphere"), "plume")

    # ---- feed system (symbolic, like the 3-D model)
    yF, yO = r_out.max() + 1.3 * rc, -(r_out.max() + 1.3 * rc)
    x_valve, x_pump = x_inj - 1.5 * rc, x_inj - 2.6 * rc
    tw, th = 1.7 * rc, 1.25 * rc
    x_tank = x_pump - 1.1 * rc - tw
    if full:
        for y0, col, frac, name in ((yF, FUEL, res.m_ft[k] / c.m_fuel_tank0, c.propellant.fuel.name),
                                    (yO, LOX, res.m_ot[k] / c.m_ox_tank0, "Liquid oxygen")):
            o = op("Propellant tanks")
            _poly(fig, [x_tank, x_tank + tw, x_tank + tw, x_tank, x_tank], [y0 - th / 2, y0 - th / 2, y0 + th / 2,
                                                                            y0 + th / 2, y0 - th / 2],
                  "rgba(148,163,184,0.15)", "#94a3b8", o, "tank", width=2)
            lvl = y0 - th / 2 + max(float(frac), 0.02) * th
            _poly(fig, [x_tank, x_tank + tw, x_tank + tw, x_tank], [y0 - th / 2, y0 - th / 2, lvl, lvl], col, col, o,
                  "liquid")
        # pipes
        pipe = lambda xs, ys, col: fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", hoverinfo="skip",
                                                            line=dict(color=col, width=4), showlegend=False,
                                                            opacity=max(op("Valves & injector"), op("Pumps"), 0.45)))
        pipe([x_tank + tw, x_valve, x_inj - 0.55 * rc, x_inj - t_inj], [yO, yO, -0.35 * rc, -0.35 * rc], LOX)
        if regen:
            x_m = x_exit
            pipe([x_tank + tw, x_valve, x_valve + 0.4 * rc, x_m, x_m], [yF, yF, r_out.max() + 0.5 * rc,
                                                                        r_out.max() + 0.5 * rc, r_out[-1]], FUEL)
            fig.add_annotation(x=0.5 * (x_inj + x_conv), y=r_out.max() + 0.5 * rc, text="cold fuel → jacket inlet",
                               showarrow=False, yshift=12, font=dict(size=11), opacity=max(op("Cooling jacket"), 0.6))
        else:
            pipe([x_tank + tw, x_valve, x_inj - 0.55 * rc, x_inj - t_inj], [yF, yF, 0.35 * rc, 0.35 * rc], FUEL)
        # pumps, turbine on the shaft between them, valves
        for y0 in (yF, yO):
            o = op("Pumps")
            th_ = np.linspace(0, 2 * np.pi, 40)
            _poly(fig, x_pump + 0.3 * rc * np.cos(th_), y0 + 0.3 * rc * np.sin(th_), "#64748b", "#1e293b", o, "pump")
            vx = [x_valve - 0.25 * rc, x_valve + 0.25 * rc, x_valve + 0.25 * rc, x_valve - 0.25 * rc,
                  x_valve - 0.25 * rc]
            vy = [y0 - 0.22 * rc, y0 + 0.22 * rc, y0 - 0.22 * rc, y0 + 0.22 * rc, y0 - 0.22 * rc]
            _poly(fig, vx, vy, "#22c55e", "#15803d", op("Valves & injector"), "valve")
        ot = op("Turbopump")
        fig.add_trace(go.Scatter(x=[x_pump, x_pump], y=[yO + 0.3 * rc, yF - 0.3 * rc], mode="lines", hoverinfo="skip",
                                 line=dict(color="#94a3b8", width=3, dash="dot"), opacity=ot, showlegend=False))
        _poly(fig, [x_pump - 0.32 * rc, x_pump + 0.32 * rc, x_pump + 0.22 * rc, x_pump - 0.22 * rc],
              [-0.35 * rc, -0.2 * rc, 0.2 * rc, 0.35 * rc], "#a855f7", "#6b21a8", ot, "turbine")
    else:
        fig.add_trace(go.Scatter(x=[x_inj - 2 * rc, x_inj - t_inj], y=[0, 0], mode="lines", hoverinfo="skip",
                                 line=dict(color=FUEL, width=4), showlegend=False))

    # ---- numbered stations (kept at full opacity when the chart's selection changes)
    y_st = r_out.max() + 0.25 * rc
    st_x = [x_inj, 0.5 * (x_inj + x_conv), 0.0, x_exit]
    for xs_ in st_x:
        fig.add_trace(go.Scatter(x=[xs_, xs_], y=[y_st, np.interp(xs_, x, r_out)], mode="lines", hoverinfo="skip",
                                 line=dict(color="#94a3b8", width=1, dash="dot"), showlegend=False))
    keep = dict(marker=dict(opacity=1.0), textfont=dict(color=INK))
    fig.add_trace(go.Scatter(x=st_x, y=[y_st] * 4, mode="markers+text", text=["1", "2", "3", "4"],
                             textfont=dict(color=INK, size=12), marker=dict(size=20, color="#f8fafc",
                                                                            line=dict(color=INK, width=1.5)),
                             selected=keep, unselected=keep,
                             hovertext=["① injector face", "② combustion chamber", "③ throat (Mach 1)",
                                        "④ nozzle exit"], hoverinfo="text", showlegend=False))

    # ---- component boundaries: dashed = transient control volume, solid = steady-flow device,
    #      dotted = boundary condition. The selected component is drawn bold in amber.
    rmax = float(r_out.max())
    pad = 0.12 * rc
    boxes = [("Combustion chamber", "combustion chamber", x_inj, x_conv, -rmax - pad, rmax + pad, "transient", "below"),
             ("Nozzle", "nozzle", x_conv, x_exit, -rmax - pad, rmax + pad, "sssf", "below"),
             ("Valves & injector", "injector", x_inj - t_inj - 0.5 * pad, x_inj, -rmax - pad, rmax + pad, "sssf",
              "left_high"),
             ("Exhaust & atmosphere", "exhaust & atmosphere", x_exit, x_exit + Lp,
              -float(rp.max()) - pad, float(rp.max()) + pad, "bc", "below")]
    if full:
        for y0, side, tank_name in ((yF, "fuel", c.propellant.fuel.name.lower()), (yO, "LOX", "liquid oxygen")):
            boxes += [("Propellant tanks", f"{tank_name} tank", x_tank - pad, x_tank + tw + pad, y0 - th / 2 - pad,
                       y0 + th / 2 + pad, "transient", "above" if y0 > 0 else "below"),
                      ("Pumps", f"{side} pump", x_pump - 0.45 * rc, x_pump + 0.45 * rc, y0 - 0.45 * rc,
                       y0 + 0.45 * rc, "sssf", "above" if y0 > 0 else "below"),
                      ("Valves & injector", f"{side} valve", x_valve - 0.4 * rc, x_valve + 0.4 * rc, y0 - 0.4 * rc,
                       y0 + 0.4 * rc, "sssf", "above" if y0 > 0 else "below")]
        boxes.append(("Turbopump", "turbine" if c.turbopump.active else "turbine (off)", x_pump - 0.5 * rc,
                      x_pump + 0.5 * rc, -0.5 * rc, 0.5 * rc, "sssf", "left"))
    style = {"transient": ("#ea580c", "dash"), "sssf": ("#2563eb", "solid"), "bc": ("#64748b", "dot")}
    for part, label, bx0, bx1, by0, by1, kind, where in boxes:
        col, dash = style[kind]
        on = part == selected
        fig.add_shape(type="rect", x0=bx0, x1=bx1, y0=by0, y1=by1, layer="above",
                      line=dict(color=ORANGE if on else col, width=3.5 if on else 1.3, dash=dash),
                      opacity=1.0 if on or selected is None else 0.55)
        lx, ly, xa, ya = {"below": ((bx0 + bx1) / 2, by0, "center", "top"),
                          "above": ((bx0 + bx1) / 2, by1, "center", "bottom"),
                          "left": (bx0, (by0 + by1) / 2, "right", "middle"),
                          "left_high": (bx0, 0.55 * by1, "right", "middle")}[where]
        fig.add_annotation(x=lx, y=ly, text=f"<b>{label}</b>" if on else label, showarrow=False, xanchor=xa,
                           yanchor=ya, font=dict(size=12 if on else 11, color=ORANGE if on else col),
                           opacity=1.0 if on or selected is None else 0.75)
    if regen:                                                   # the jacket: outline of the coolant band itself
        on = selected == "Cooling jacket"
        for sgn in (1, -1):
            fig.add_trace(go.Scatter(x=np.r_[x, x[::-1], x[0]], y=sgn * np.r_[r + liner, (r + liner + chan)[::-1],
                                                                            r[0] + liner],
                                     mode="lines", hoverinfo="skip", showlegend=False,
                                     line=dict(color=ORANGE if on else "#2563eb", width=3 if on else 1)))
        fig.add_annotation(x=0.5 * (x_conv + x_exit), y=rmax + pad, text="<b>cooling jacket</b>" if on else
                           "cooling jacket (blue band)", showarrow=False, yanchor="bottom", xanchor="center",
                           font=dict(size=12 if on else 11, color=ORANGE if on else "#2563eb"), yshift=14)

    # ---- click targets: an invisible grid of points covering each part, so a click anywhere on it selects it
    x_lo = (x_tank - 0.3 * rc) if full else x_inj - 2.4 * rc
    x_hi = x_exit + Lp * 1.02
    step = (x_hi - x_lo) / 110.0                                # ~12 px apart on a ~1300 px wide chart
    cx, cy, cn = [], [], []

    def cover(part, xa_, xb_, half_height, y_mid=0.0, inner=None):
        """Grid points for `part` over [xa_, xb_]; half_height(x) bounds |y - y_mid|; inner(x) excludes |y| < it."""
        for xv in np.arange(xa_, xb_ + 1e-9, step):
            hh = float(half_height(xv))
            for yv in np.arange(-hh, hh + 1e-9, step):
                if inner is not None and abs(yv + y_mid) < inner(xv):
                    continue
                cx.append(float(xv)); cy.append(float(yv + y_mid)); cn.append(part)

    inner_r = lambda xv: float(np.interp(xv, x, r)) + liner
    cover("Combustion chamber", x_inj, x_conv, lambda xv: inner_r(xv))
    cover("Nozzle", x_conv, x_exit, lambda xv: inner_r(xv))
    cover("Valves & injector", x_inj - t_inj, x_inj, lambda xv: rmax)
    cover("Exhaust & atmosphere", x_exit + step, x_exit + Lp,
          lambda xv: float(np.interp((xv - x_exit) / Lp, s, rp)))
    if regen:                                                   # one row per band, drawn last so it wins
        for sgn in (1, -1):
            for xv in np.arange(x_inj, x_exit + 1e-9, step / 2):
                cx.append(float(xv)); cy.append(sgn * (float(np.interp(xv, x, r)) + liner + chan / 2))
                cn.append("Cooling jacket")
    if full:
        for y0 in (yF, yO):
            cover("Propellant tanks", x_tank, x_tank + tw, lambda xv: th / 2, y0)
            cover("Pumps", x_pump - 0.4 * rc, x_pump + 0.4 * rc, lambda xv: 0.4 * rc, y0)
            cover("Valves & injector", x_valve - 0.35 * rc, x_valve + 0.35 * rc, lambda xv: 0.35 * rc, y0)
        cover("Turbopump", x_pump - 0.45 * rc, x_pump + 0.45 * rc, lambda xv: 0.45 * rc)
    hidden = dict(marker=dict(opacity=0.0))
    fig.add_trace(go.Scatter(x=cx, y=cy, mode="markers", customdata=cn, name="parts", showlegend=False,
                             marker=dict(size=14, color="#ffffff", opacity=0.0), selected=hidden, unselected=hidden,
                             hovertemplate="<b>%{customdata}</b><br>click to explore<extra></extra>"))

    # ---- frame
    y_hi = (yF + th / 2 + 0.75 * rc) if full else rmax + 0.9 * rc
    fig.add_annotation(x=1.0, y=1.0, xref="paper", yref="paper", xanchor="right", yanchor="top", showarrow=False,
                       text="<span style='color:#ea580c'>- - dashed</span> = transient control volume · "
                            "<span style='color:#2563eb'>— solid</span> = steady-flow device · "
                            "<span style='color:#64748b'>··· dotted</span> = boundary condition",
                       font=dict(size=11))
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10), hovermode="closest", dragmode=False,
                      title=dict(text="Section through the engine · click any part to explore it",
                                 font=dict(size=15)),
                      xaxis=dict(visible=False, range=[x_lo, x_hi], fixedrange=True),
                      yaxis=dict(visible=False, range=[-y_hi, y_hi], scaleanchor="x", scaleratio=1, fixedrange=True),
                      clickmode="event+select")
    return fig


# ==========================================================================================
# Explanation diagrams (one per part)
# ==========================================================================================
def _canvas(title, height=300, xr=(0, 10), yr=(0, 5)):
    fig = go.Figure()
    fig.update_layout(title=dict(text=title, font=dict(size=14)), height=height, hovermode=False,
                      margin=dict(l=10, r=10, t=40, b=10),
                      xaxis=dict(visible=False, range=list(xr), fixedrange=True),
                      yaxis=dict(visible=False, range=list(yr), fixedrange=True))
    return fig


def _box(fig, x0, y0, x1, y1, fill, line, dash="solid", width=2):
    fig.add_shape(type="rect", x0=x0, y0=y0, x1=x1, y1=y1, fillcolor=fill, line=dict(color=line, dash=dash, width=width))


def _arrow(fig, x0, y0, x1, y1, text="", color="#94a3b8", xshift=0, yshift=0, size=12, pos="above"):
    fig.add_annotation(x=x1, y=y1, ax=x0, ay=y0, axref="x", ayref="y", xref="x", yref="y", showarrow=True,
                       arrowhead=3, arrowwidth=2.5, arrowcolor=color, text="")
    if text:
        fig.add_annotation(x=(x0 + x1) / 2, y=(y0 + y1) / 2, text=text, showarrow=False, xshift=xshift,
                           yshift=yshift if yshift else (14 if pos == "above" else -14), font=dict(size=size))


def _text(fig, x, y, text, size=12, color=None, **kw):
    fig.add_annotation(x=x, y=y, text=text, showarrow=False, font=dict(size=size, color=color), **kw)


def _cv_label(fig, x, y, kind):
    col = "#ea580c" if kind == "transient" else "#3b82f6"
    _text(fig, x, y, "transient control volume (dashed)" if kind == "transient" else "steady-flow device (solid)",
          size=11, color=col)


def diagram_tanks(res, k):
    c = res.config
    fig = _canvas("A tank is a control volume that only loses mass", xr=(0, 10), yr=(0, 5.2))
    for x0, col, m, m0, nm, md in ((1.0, FUEL, res.m_ft[k], c.m_fuel_tank0, "fuel", res.mdot_f[k]),
                                   (5.6, LOX, res.m_ot[k], c.m_ox_tank0, "LOX", res.mdot_ox[k])):
        _box(fig, x0, 0.8, x0 + 2.2, 4.2, "rgba(148,163,184,0.12)", "#c2410c", dash="dash")
        _box(fig, x0 + 0.05, 0.85, x0 + 2.15, 0.85 + 3.3 * m / m0, col, col, width=0)
        _text(fig, x0 + 1.1, 4.55, f"<b>{nm} tank</b>  {m:.1f} / {m0:.0f} kg")
        _arrow(fig, x0 + 2.2, 1.2, x0 + 3.9, 1.2, f"ṁ out {md:.2f} kg/s", col)
    _text(fig, 5, 0.35, "dm/dt = −ṁ : the level falls as long as the valves are open", size=12)
    return fig


def diagram_pumps(res, k):
    from core.flow_devices import pump_power
    c = res.config
    fig = _canvas("A pump is a steady-flow device: same ṁ in and out, pressure raised by shaft work",
                  xr=(0, 10), yr=(0, 5))
    W = pump_power(res.mdot_f[k], 3e5, c.p_fuel_supply, c.propellant.fuel.rho, c.pump_efficiency)
    fig.add_shape(type="circle", x0=4, y0=1.6, x1=6, y1=3.6, fillcolor="rgba(100,116,139,0.25)",
                  line=dict(color="#3b82f6", width=2.5))
    _text(fig, 5, 2.6, "<b>pump</b>")
    _arrow(fig, 1.0, 2.6, 4.0, 2.6, f"in: 3 bar · {res.mdot_f[k]:.2f} kg/s", FUEL)
    _arrow(fig, 6.0, 2.6, 9.2, 2.6, f"out: {c.p_fuel_supply/1e5:.0f} bar · {res.mdot_f[k]:.2f} kg/s", FUEL)
    _arrow(fig, 5, 4.9, 5, 3.6, "", "#a855f7")
    _text(fig, 5, 4.75, f"shaft power Ẇ = ṁΔp/(ρη) = {W/1e3:.1f} kW", xshift=0, yshift=0, size=12)
    _text(fig, 5, 0.9, f"Fuel pump shown; η_p = {c.pump_efficiency:.2f}. The LOX pump works the same way.", size=11)
    _cv_label(fig, 5, 0.35, "sssf")
    return fig


def diagram_valves(res, k):
    """Pressure staircase: each element in a line takes its share of the pump pressure."""
    c = res.config
    s = res.stroke[k]
    fuel, ox = c.propellant.fuel, c.propellant.ox
    def vdp(m, rho, cda, op_):
        a = cda * op_ * s
        return m * m / (2 * rho * a * a) if a > 1e-12 and m > 0 else 0.0
    steps_f = [("pump out", c.p_fuel_supply), ("after valve", c.p_fuel_supply - vdp(res.mdot_f[k], fuel.rho,
                                                                                    c.valve_cda_fuel, c.fuel_valve))]
    steps_f.append(("after jacket", steps_f[-1][1] - res.dp_jacket[k]))
    steps_f.append(("chamber", res.p_c[k]))
    steps_o = [("pump out", c.p_ox_supply), ("after valve", c.p_ox_supply - vdp(res.mdot_ox[k], ox.rho,
                                                                               c.valve_cda_ox, c.ox_valve))]
    steps_o.append(("after jacket", steps_o[-1][1]))
    steps_o.append(("chamber", res.p_c[k]))
    fig = go.Figure()
    for steps, col, nm, tp in ((steps_f, FUEL, "Fuel line", "top left"), (steps_o, LOX, "LOX line", "bottom right")):
        fig.add_trace(go.Scatter(
            x=list(range(4)), y=[v / 1e5 for _, v in steps], mode="lines+markers+text",
            line=dict(color=col, width=4, shape="hv"), marker=dict(size=9), name=nm,
            text=[f"{v/1e5:.0f} bar" for _, v in steps], textposition=tp,
            textfont=dict(color=col, size=12), hovertemplate=f"%{{y:.1f}} bar<extra>{nm}</extra>"))
    for xi, lab in ((0.5, "mixing valve Δp"), (1.5, "cooling jacket Δp<br>(fuel only)"), (2.5, "injector Δp")):
        fig.add_vrect(x0=xi - 0.5, x1=xi + 0.5, fillcolor="#94a3b8", opacity=0.07, line_width=0)
        fig.add_annotation(x=xi + 0.5, y=1.0, yref="paper", text=lab, showarrow=False, yanchor="bottom",
                           font=dict(size=11, color="#94a3b8"))
    p_all = [v / 1e5 for _, v in steps_f + steps_o]
    fig.update_yaxes(range=[min(p_all) - 0.18 * (max(p_all) - min(p_all)) - 2,
                            max(p_all) + 0.18 * (max(p_all) - min(p_all)) + 2])
    fig.update_layout(title="Pressure staircase: every element takes a bite out of the pump pressure",
                      height=360, margin=dict(t=90), hovermode="x unified",
                      xaxis=dict(title="Position along feed line", tickvals=[0, 1, 2, 3], range=[-0.5, 3.5],
                                 ticktext=["pump exit", "after valve", "after jacket", "in chamber"]),
                      yaxis_title="Pressure (bar)")
    return fig


def diagram_jacket(res, k):
    """Thermal-resistance circuit at the hottest station."""
    js = res.jackets[k]
    i = int(np.argmax(js.T_wg))
    c = res.config
    cooled = getattr(c, "cooling", "regen") == "regen"
    mat = c.jacket.material
    wall_col = "#b45309" if "copper" in mat.lower() else "#64748b"
    if cooled:
        T = [js.T_aw[i], js.T_wg[i], js.T_wc[i], js.T_cool[i]]
        names = ["hot gas<br>(recovery T)", "wall, gas side", "wall, coolant side", "fuel in channel"]
        res_lab = ["1/h_g<br>gas film", f"t_w/k_w<br>{mat}", "1/h_c<br>coolant film"]
        xs = [0.8, 3.6, 6.4, 9.2]
        cols = ["#ef4444", "#f97316", "#eab308", COOL]
        title = f"Heat flows through three resistances in series ({mat}, x = {1000*js.x[i]:.0f} mm)"
        bottom = f"heat flux q″ = {js.q[i]/1e6:.1f} MW/m²  →  wall limit {c.jacket.T_wall_limit:.0f} K"
    else:
        T = [js.T_aw[i], js.T_wg[i], js.T_wc[i]]
        names = ["hot gas<br>(recovery T)", "bare wall<br>(gas side)", "bare wall<br>(outer face)"]
        res_lab = ["1/h_g<br>gas film", f"t_w/k_w<br>{mat}"]
        xs = [1.5, 5.0, 8.5]
        cols = ["#ef4444", "#f97316", wall_col]
        title = f"Bare wall — cooling off ({mat}, x = {1000*js.x[i]:.0f} mm)"
        bottom = (f"cooling off: no fuel in jacket (q″ = {js.q[i]/1e6:.1f} MW/m²)  ·  "
                  f"wall limit {c.jacket.T_wall_limit:.0f} K")
    fig = _canvas(title, height=300, xr=(0, 10), yr=(0, 5))
    for j, label in enumerate(res_lab):
        zx = np.linspace(xs[j] + 0.35, xs[j + 1] - 0.35, 13)
        zy = 2.6 + np.array([0, 0.35, -0.35] * 4 + [0])[:13]
        fig.add_trace(go.Scatter(x=np.r_[xs[j], zx, xs[j + 1]], y=np.r_[2.6, zy, 2.6], mode="lines",
                                 line=dict(color="#94a3b8", width=2.5), hoverinfo="skip", showlegend=False))
        _text(fig, (xs[j] + xs[j + 1]) / 2, 1.55, label, size=10.5)
    for xx, tt, nm, col in zip(xs, T, names, cols):
        fig.add_shape(type="circle", x0=xx - 0.32, y0=2.28, x1=xx + 0.32, y1=2.92, fillcolor=col,
                      line=dict(color=INK, width=1))
        _text(fig, xx, 3.55, f"<b>{tt:.0f} K</b>")
        _text(fig, xx, 4.25, nm, size=11)
    _arrow(fig, 1.2, 0.7, 8.8, 0.7, bottom, "#ef4444", pos="below")
    return fig


def diagram_chamber(res, k):
    """Explain chamber storage and show residence time when gas leaves the nozzle."""
    fig = _canvas("The chamber is a control volume that stores gas", xr=(0, 10), yr=(0, 5))
    _box(fig, 3.0, 1.0, 7.0, 4.0, "rgba(234,88,12,0.10)", "#c2410c", dash="dash")
    _text(fig, 5, 3.3, f"<b>m = {res.m_c[k]*1000:.1f} g</b>")
    _text(fig, 5, 2.6, f"p = {res.p_c[k]/1e5:.1f} bar · T = {res.T_c[k]:.0f} K")
    _text(fig, 5, 1.9, "dm/dt = ṁ_in − ṁ_out", size=12)
    _text(fig, 5, 1.35, "dU/dt = Ḣ_in − ṁ_out·h", size=12)
    _arrow(fig, 0.4, 2.5, 3.0, 2.5, f"ṁ_in {res.mdot_in[k]:.2f} kg/s", "#16a34a")
    _arrow(fig, 7.0, 2.5, 9.6, 2.5, f"ṁ_out {res.mdot_out[k]:.2f} kg/s", "#ef4444")
    if res.mdot_out[k] > 0:
        tau_ms = 1000 * res.m_c[k] / res.mdot_out[k]
        note = f"Steady when ṁ_in = ṁ_out. Residence time m/ṁ ≈ {tau_ms:.1f} ms."
    else:
        note = "No flow through the nozzle. Residence time is unavailable."
    _text(fig, 5, 0.45, note, size=11)
    _cv_label(fig, 5, 4.55, "transient")
    return fig


def diagram_nozzle(res, k):
    """Show how the converging and diverging sections behave in the current flow regime."""
    geom = res.config.nozzle
    x, r = engine_contour(geom, 160, 0.0)
    x, r = np.array(x) * 1000, np.array(r) * 1000
    fig = go.Figure()
    for sgn in (1, -1):
        fig.add_trace(go.Scatter(x=x, y=sgn * r, mode="lines", line=dict(color=COPPER, width=4), hoverinfo="skip",
                                 showlegend=False))
    xa, xb = x[0], x[-1]
    fig.add_vrect(x0=xa, x1=0, fillcolor="#3b82f6", opacity=0.08, line_width=0)
    fig.add_vrect(x0=0, x1=xb, fillcolor="#ef4444", opacity=0.08, line_width=0)
    ann = lambda xx, yy, txt, anchor="center": fig.add_annotation(x=xx, y=yy, text=txt, showarrow=False,
                                                                   xanchor=anchor, font=dict(size=12))
    regime = res.regime[k]
    if regime == "No flow":
        ann(xa, 0, "<b>converging</b>", "right")
        ann(0, r.max() * 1.45, "<b>throat</b> · no flow")
        diverging, exit_text = "", "No flow at exit"
    else:
        ann(xa, 0, "<b>converging</b><br>subsonic, M < 1<br>area ↓ → speed ↑", "right")
        if regime.startswith("Subsonic"):
            throat, diverging = "subsonic, M < 1", "subsonic · flow slows"
        elif regime.startswith("Normal shock"):
            throat, diverging = "M = 1 (choked)", "normal shock · exit flow is subsonic"
        else:
            throat, diverging = "M = 1 (choked)", "supersonic, M > 1<br>area ↑ → speed ↑"
        ann(0, r.max() * 1.45, f"<b>throat</b> · {throat}")
        exit_text = f"exit: M = {res.Me[k]:.2f}<br>p_e = {res.pe[k]/1e5:.2f} bar"
        _arrow(fig, xa * 0.9, 0, xb * 0.85, 0, "", "#94a3b8")
    ann(xb * 0.62, -r.max() * 1.45, f"<b>diverging</b> {diverging}")
    fig.add_annotation(x=xb, y=0, text=f"{exit_text}<br>p_a = {res.pa[k]/1e5:.2f} bar",
                       showarrow=False, xanchor="left", xshift=8,
                       font=dict(size=12))
    fig.update_layout(title="Why a converging–diverging nozzle accelerates gas past Mach 1", height=320,
                      hovermode=False, xaxis=dict(visible=False, range=[xa - 0.75 * (xb - xa), xb * 1.6]),
                      yaxis=dict(visible=False, range=[-r.max() * 1.8, r.max() * 1.8], scaleanchor="x"),
                      margin=dict(l=10, r=10, t=40, b=10))
    return fig


def diagram_turbopump(res, k):
    from core.turbopump import delivered_power
    c = res.config
    tp = c.turbopump
    fig = _canvas("One shaft: the turbine's power must cover both pumps", xr=(0, 10), yr=(0, 5))
    fig.add_shape(type="line", x0=1.2, y0=2.5, x1=9.0, y1=2.5, line=dict(color="#94a3b8", width=6))
    _box(fig, 0.8, 1.6, 2.6, 3.4, "rgba(168,85,247,0.20)", "#a855f7")
    _text(fig, 1.7, 2.5, "<b>turbine</b>")
    for xx, nm, col in ((5.0, "fuel pump", FUEL), (7.8, "LOX pump", LOX)):
        fig.add_shape(type="circle", x0=xx - 0.8, y0=1.7, x1=xx + 0.8, y1=3.3, fillcolor="rgba(100,116,139,0.2)",
                      line=dict(color=col, width=3))
        _text(fig, xx, 2.5, nm, size=11)
    Wt, Wp = res.turbine_power[k], res.pump_power[k]
    _text(fig, 3.6, 3.7, f"η_m·Ẇ_turbine = {delivered_power(c, Wt)/1e3:.0f} kW  →", size=12)
    _text(fig, 6.4, 0.9, f"pumps need {Wp/1e3:.0f} kW", size=12)
    if tp.cycle == "gas_generator":
        _arrow(fig, 1.7, 4.8, 1.7, 3.4, "", "#ef4444")
        gg_txt = f"{res.mdot_gg[k]:.3f} kg/s" if math.isfinite(res.mdot_gg[k]) else "cycle cannot close"
        _text(fig, 1.7, 4.85, f"gas-generator gas {tp.T_inlet:.0f} K · {gg_txt}", size=11)
        _arrow(fig, 1.7, 1.6, 1.7, 0.4, "", "#94a3b8")
        _text(fig, 3.3, 0.35, "dumped overboard (lowers system Isp)", size=11)
    elif tp.cycle == "expander":
        _arrow(fig, 1.7, 4.8, 1.7, 3.4, "", FUEL)
        _text(fig, 1.7, 4.85, f"jacket-heated fuel {res.T_fuel_inj[k]:.0f} K", size=11)
        _arrow(fig, 1.7, 1.6, 1.7, 0.4, "", FUEL)
        _text(fig, 2.9, 0.35, "on to the injector (nothing dumped)", size=11)
    else:
        _text(fig, 5, 4.6, "No power cycle selected: pump pressures are simply imposed.", size=11)
    return fig


def diagram_exhaust(res, k):
    """Compare plume shapes and highlight the actual supersonic expansion regime, if present."""
    pe, pa = res.pe[k], res.pa[k]
    fig = _canvas("Exit pressure vs outside pressure decides the plume shape", xr=(0, 12), yr=(0, 5))
    cases = [("over-expanded", "p_e < p_a", -0.4), ("ideally expanded", "p_e = p_a", 0.0),
             ("under-expanded", "p_e > p_a", 1.0)]
    regime = res.regime[k]
    now = next((i for i, (name, _, _) in enumerate(cases) if regime.lower().startswith(name)), None)
    for i, (nm, rel, kf) in enumerate(cases):
        x0 = 0.6 + i * 4.0
        s = np.linspace(0, 1, 30)
        rp = 0.55 * (1 + 2 * kf * s) * (1 - s) ** 0.8
        on = i == now
        fig.add_trace(go.Scatter(x=np.r_[x0 + 0.6 + s * 2.6, (x0 + 0.6 + s * 2.6)[::-1]], y=np.r_[2.6 + rp, (2.6 - rp)[::-1]],
                                 fill="toself", fillcolor=f"rgba(251,146,60,{0.7 if on else 0.2:.2f})",
                                 line=dict(color=ORANGE if on else "#94a3b8", width=2 if on else 1), hoverinfo="skip",
                                 showlegend=False))
        fig.add_trace(go.Scatter(x=[x0, x0 + 0.6, x0 + 0.6, x0], y=[2.3, 2.05, 3.15, 2.9], fill="toself",
                                 fillcolor=COPPER, line=dict(color=COPPER), hoverinfo="skip", showlegend=False))
        _text(fig, x0 + 1.8, 4.2, ("<b>" + nm + "</b>") if on else nm, size=12)
        _text(fig, x0 + 1.8, 0.9, rel + ("  ← you are here" if on else ""), size=11)
    note = regime if now is None else f"{regime} · p_e = {pe/1e5:.3f} bar · p_a = {pa/1e5:.3f} bar"
    _text(fig, 6, 0.3, note, size=12)
    return fig


DIAGRAMS = {"Propellant tanks": diagram_tanks, "Pumps": diagram_pumps, "Valves & injector": diagram_valves,
            "Cooling jacket": diagram_jacket, "Combustion chamber": diagram_chamber, "Nozzle": diagram_nozzle,
            "Turbopump": diagram_turbopump, "Exhaust & atmosphere": diagram_exhaust}


def part_diagram(part, res, k):
    return DIAGRAMS[part](res, k)
