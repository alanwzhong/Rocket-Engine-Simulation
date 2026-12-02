"""
2-D system schematic: each component is drawn as a simplified side view of its real shape.

Tanks are capsules with the liquid level at that instant, pumps a volute with its discharge, valves the usual bow
tie with a stem, the cooling jacket a heat-exchanger tube, the injector a face plate with spray, and the chamber
converges to the throat of a bell nozzle (with a plume while it produces thrust). Transient control volumes keep
dashed orange outlines and steady-flow (SSSF) devices solid blue ones -- the project brief requires the two to be
clearly distinguished.
"""
from __future__ import annotations

import plotly.graph_objects as go

W, G = 1.7, 0.9          # cell width, glyph height
DX, DY = 2.25, 2.05      # grid pitch (each row leaves room for the label under its glyph)
K = 0.5523               # cubic-Bezier constant for a quarter ellipse
PIPE = "#94a3b8"
FLAME, PLUME = "#f97316", "#fed7aa"


def _dark():
    try:
        from viz import plots
        return plots.DARK
    except Exception:
        return False


def _poly(pts, close=True):
    return "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in pts) + (" Z" if close else "")


def _capsule(cx, yb, yt, r, d):
    """Vertical tank: straight sides from yb to yt with elliptical domes of height d."""
    return (f"M {cx - r},{yb} L {cx - r},{yt} C {cx - r},{yt + K * d} {cx - K * r},{yt + d} {cx},{yt + d} "
            f"C {cx + K * r},{yt + d} {cx + r},{yt + K * d} {cx + r},{yt} L {cx + r},{yb} "
            f"C {cx + r},{yb - K * d} {cx + K * r},{yb - d} {cx},{yb - d} "
            f"C {cx - K * r},{yb - d} {cx - r},{yb - K * d} {cx - r},{yb} Z")


def _style(b):
    """Fill and outline of a component: kind (transient/SSSF), open/closed, highlighted or faded."""
    transient = b["kind"] == "transient"
    fill = "#fde2d4" if transient else "#d6e6fb"
    if "on" in b:
        fill = "#c7f0d8" if b["on"] else "#f6c6c6"
    hl = b.get("hl", False)
    if hl:
        fill = "#fef3c7"
    line = dict(dash="dash" if transient else "solid", width=4 if hl else 2,
                color="#f59e0b" if hl else ("#c0552b" if transient else "#2a5db0"))
    return dict(fillcolor=fill, line=line, opacity=1.0 if (hl or not b.get("dim")) else 0.45)


def _glyph(b, x0, cy):
    """[(svg path or circle box, style overrides)] for one component, plus its port positions."""
    shape, cx = b["shape"], x0 + W / 2
    body, extra = [], []                 # body: outlined in the component style; extra: pipes, liquid, flame
    pipe = lambda pts: extra.append((_poly(pts, close=False), dict(line=dict(color=PIPE, width=3), layer="below")))
    ports = {"in": (x0, cy), "out": (x0 + W, cy)}
    if shape == "tank":
        r, yb, yt, d = 0.3, cy - 0.27, cy + 0.27, 0.13
        body.append(_capsule(cx, yb, yt, r, d))
        lvl = b.get("level")
        if lvl is not None and lvl > 0.005:              # liquid left in the tank at this instant
            r, d = r * 0.86, d * 0.8                     # inset, so the tank outline stays visible
            y = yb - d + min(lvl, 1.0) * (yt - yb + 2 * d)
            if y <= yb:
                pts = _poly([(cx - r * 0.9, max(y, yb - d * 0.7)), (cx + r * 0.9, max(y, yb - d * 0.7)),
                             (cx, yb - d)])
            else:
                yy = min(y, yt)
                pts = (f"M {cx - r},{yy} L {cx - r},{yb} C {cx - r},{yb - K * d} {cx - K * r},{yb - d} {cx},{yb - d} "
                       f"C {cx + K * r},{yb - d} {cx + r},{yb - K * d} {cx + r},{yb} L {cx + r},{yy} Z")
            extra.append((pts, dict(fillcolor=b.get("liquid", "#60a5fa"), line=dict(width=0), opacity=0.75)))
        pipe([(cx + 0.3, cy - 0.2), (x0 + W, cy - 0.2), (x0 + W, cy)])
    elif shape == "pump":
        r = 0.27
        pipe([(x0, cy), (cx - r, cy)])                                    # suction into the eye
        body.append(_poly([(cx, cy + r), (cx + 0.55, cy + r), (cx + 0.55, cy + r - 0.15), (cx + 0.2, cy + 0.05)]))
        body.append(("circle", cx - r, cy - r, cx + r, cy + r))          # volute casing
        for a, c in ((0.12, 0.2), (-0.12, -0.2)):                         # impeller vanes
            extra.append((_poly([(cx, cy), (cx + c, cy + a)], close=False),
                          dict(line=dict(color="#2a5db0", width=1.5))))
        extra.append((_poly([(cx, cy), (cx - 0.2, cy + 0.12)], close=False),
                      dict(line=dict(color="#2a5db0", width=1.5))))
        pipe([(cx + 0.55, cy + r - 0.075), (x0 + W, cy + r - 0.075), (x0 + W, cy)])
    elif shape == "valve":
        pipe([(x0, cy), (cx - 0.32, cy)])
        pipe([(cx + 0.32, cy), (x0 + W, cy)])
        body.append(_poly([(cx - 0.32, cy + 0.2), (cx - 0.32, cy - 0.2), (cx, cy)]))
        body.append(_poly([(cx + 0.32, cy + 0.2), (cx + 0.32, cy - 0.2), (cx, cy)]))
        extra.append((_poly([(cx, cy), (cx, cy + 0.32)], close=False), dict(line=dict(color=PIPE, width=2.5))))
        body.append(_poly([(cx - 0.16, cy + 0.32), (cx + 0.16, cy + 0.32), (cx + 0.16, cy + 0.44),
                           (cx - 0.16, cy + 0.44)]))                       # actuator
    elif shape == "jacket":
        x1, x2 = x0 + 0.18, x0 + W - 0.18
        pipe([(x0, cy), (x1, cy)])
        pipe([(x2, cy), (x0 + W, cy)])
        body.append(_poly([(x1, cy + 0.22), (x2, cy + 0.22), (x2, cy - 0.22), (x1, cy - 0.22)]))
        if b.get("active", True):                                          # coolant coil through the wall
            n = 7
            zig = [(x1 + 0.08 + i * (x2 - x1 - 0.16) / n, cy + (0.13 if i % 2 else -0.13)) for i in range(n + 1)]
            extra.append((_poly(zig, close=False), dict(line=dict(color="#c0552b", width=2))))
        else:
            extra.append((_poly([(x1, cy), (x2, cy)], close=False), dict(line=dict(color=PIPE, width=2, dash="dot"))))
    elif shape == "injector":
        px = x0 + W - 0.5
        pipe([(x0, cy + 0.15), (px - 0.18, cy + 0.15)])                   # fuel manifold inlet
        pipe([(x0, cy - 0.22), (px - 0.18, cy - 0.22)])                   # oxidizer manifold inlet
        body.append(_poly([(px - 0.18, cy + 0.38), (px + 0.1, cy + 0.38), (px + 0.1, cy - 0.38),
                           (px - 0.18, cy - 0.38)]))
        for dy in (-0.24, -0.08, 0.08, 0.24):                              # spray from the face plate
            extra.append((_poly([(px + 0.1, cy + dy), (x0 + W, cy + dy * 1.25)], close=False),
                          dict(line=dict(color=PIPE, width=1.5, dash="dot"))))
        ports["in2"] = (x0, cy - 0.22)
        ports["in"] = (x0, cy + 0.15)
    elif shape == "chamber":
        rc, rt, xc = 0.38, 0.12, x0 + W - 0.5
        body.append(_poly([(x0, cy + rc), (xc, cy + rc), (x0 + W, cy + rt), (x0 + W, cy - rt), (xc, cy - rc),
                           (x0, cy - rc)]))
        burn = b.get("burn", 0.0)
        if burn > 0.01:                                                     # combustion: stronger at high p_c
            extra.append((_poly([(x0 + 0.08, cy + rc * 0.7), (xc, cy + rc * 0.55), (x0 + W - 0.05, cy),
                                 (xc, cy - rc * 0.55), (x0 + 0.08, cy - rc * 0.7)]),
                          dict(fillcolor=FLAME, line=dict(width=0), opacity=0.2 + 0.6 * min(burn, 1.0))))
    elif shape == "nozzle":
        xt = b.get("x_throat", x0)                       # joined to the chamber: the bell starts at the throat
        rt, re, xe = 0.12, b.get("exit_r", 0.36), x0 + W - 0.15
        body.append(f"M {xt},{cy + rt} Q {xt + 0.5},{cy + rt + 0.02} {xe},{cy + re} L {xe},{cy - re} "
                    f"Q {xt + 0.5},{cy - rt - 0.02} {xt},{cy - rt} Z")
        plume = min(b.get("plume", 0.0), 1.0)
        if plume > 0.01:                                 # exhaust: pale outer jet, brighter core
            L = 0.3 + 0.55 * plume
            extra.append((_poly([(xe, cy + re * 0.92), (xe + L, cy + re * 0.25), (xe + L * 1.1, cy),
                                 (xe + L, cy - re * 0.25), (xe, cy - re * 0.92)]),
                          dict(fillcolor=PLUME, line=dict(width=0), opacity=0.3 + 0.35 * plume)))
            extra.append((_poly([(xe, cy + re * 0.5), (xe + L * 0.7, cy), (xe, cy - re * 0.5)]),
                          dict(fillcolor=FLAME, line=dict(width=0), opacity=0.35 + 0.45 * plume)))
    return body, extra, ports


def schematic(blocks, links, height=None):
    """
    blocks: list of dicts {id, name, col, row, kind: 'transient'|'sssf', shape, text, on/hl/dim (optional),
            plus shape options: level, liquid (tank), active (jacket), burn (chamber), exit_r, plume (nozzle)}
    links : list of (from_id, to_id) or (from_id, to_id, to_port); "joined" links (chamber -> nozzle) are drawn as
            the throat itself instead of an arrow
    """
    dark = _dark()
    ink, sub = ("#e2e8f0", "#94a3b8") if dark else ("#0f172a", "#475569")
    fig = go.Figure()
    shapes, pos = [], {}
    by_id = {b["id"]: b for b in blocks}
    for link in links:                            # a joined nozzle starts right at the chamber's throat
        if len(link) > 2 and link[2] == "joined":
            by_id[link[1]]["x_throat"] = by_id[link[0]]["col"] * DX + W
    for b in blocks:
        x0, y0 = b["col"] * DX, -b["row"] * DY
        cy = y0 + G / 2
        style = _style(b)
        body, extra, ports = _glyph(b, x0, cy)
        pos[b["id"]] = (x0, cy, ports, b)
        for path, st in extra:                    # pipes run under the components
            if st.get("layer") == "below":
                shapes.append(dict(type="path", path=path, **st))
        for g in body:
            if isinstance(g, tuple):
                shapes.append(dict(type="circle", x0=g[1], y0=g[2], x1=g[3], y1=g[4], **style))
            else:
                shapes.append(dict(type="path", path=g, **style))
        for path, st in extra:                    # liquid, flame, vanes, coil and plume sit on top of the body
            if st.get("layer") != "below":
                shapes.append(dict(type="path", path=path, **st))
        faded = b.get("dim") and not b.get("hl")
        fig.add_annotation(x=x0 + W / 2, y=y0 - 0.2, text=f"<b>{b['name']}</b>", showarrow=False, yanchor="middle",
                           font=dict(size=12, color=sub if faded else ink))
        fig.add_annotation(x=x0 + W / 2, y=y0 - 0.42, text=b.get("text", ""), showarrow=False, yanchor="top",
                           font=dict(size=11, color=sub))
    for link in links:
        a, b_id = link[0], link[1]
        port = link[2] if len(link) > 2 else "in"
        xa0, cya, pa, _ = pos[a]
        xb0, cyb, pb, bb = pos[b_id]
        (xs, ys), (xe, ye) = pa["out"], pb.get(port, pb["in"])
        if port == "joined":                      # drawn as the nozzle itself (see x_throat)
            continue
        if abs(ys - ye) < 1e-9:
            fig.add_annotation(x=xe, y=ye, ax=xs, ay=ys, xref="x", yref="y", axref="x", ayref="y", text="",
                               showarrow=True, arrowhead=3, arrowwidth=2, arrowcolor=PIPE)
        else:                                     # elbow: along the lower row, up the gap, then into the port
            xg = xe - (DX - W) / 2
            shapes.append(dict(type="path", path=_poly([(xs, ys), (xg, ys), (xg, ye)], close=False),
                               line=dict(color=PIPE, width=2)))
            fig.add_annotation(x=xe, y=ye, ax=xg, ay=ye, xref="x", yref="y", axref="x", ayref="y", text="",
                               showarrow=True, arrowhead=3, arrowwidth=2, arrowcolor=PIPE)
    cols = max(b["col"] for b in blocks) + 1
    rows = max(b["row"] for b in blocks) + 1
    y_lo = -(rows - 1) * DY - 1.25
    fig.add_annotation(x=(cols * DX - (DX - W)) / 2, y=y_lo + 0.12, showarrow=False, font=dict(size=11, color=sub),
                       text="dashed orange outline = transient control volume · "
                            "solid blue outline = steady-flow (SSSF) device")
    x_hi = cols * DX - (DX - W) + 0.75           # room for the exhaust plume
    # equal x/y scale keeps the shapes true; size the height for a typical ~1100 px wide content column
    auto_h = max(260, int(20 + (G + 0.45 - y_lo) * 1100 / (x_hi + 0.2)))
    fig.update_layout(shapes=shapes, height=height or auto_h, hovermode=False,
                      # constrain="domain": keep the ranges and shrink the drawing area instead (constraining by
                      # range rewrites the ranges, which then keep growing on every resize, e.g. in a hidden tab)
                      xaxis=dict(visible=False, range=[-0.2, x_hi], fixedrange=True, constrain="domain"),
                      yaxis=dict(visible=False, range=[y_lo, G + 0.45], scaleanchor="x", scaleratio=1,
                                 fixedrange=True, constrain="domain"),
                      plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=10, r=10, t=10, b=10), showlegend=False)
    return fig


def _exit_r(nozzle):
    """Drawn exit radius: grows with the expansion ratio, capped to the glyph."""
    return min(0.45, 0.12 * max(nozzle.expansion_ratio, 1.0) ** 0.5)


def basic_schematic(res, k):
    cfg = res.config
    valve_open = cfg.valve_open_time <= res.t[k] < cfg.valve_close_time
    blowdown = cfg.feed_mode == "blowdown"
    feed_text = (f"p = {res.p_t[k]/1e5:.0f} bar<br>m = {res.m_t[k]:.2f} kg" if blowdown
                 else f"T<sub>in</sub> = {cfg.T_feed:.0f} K")
    p_max, f_max = float(res.p_c.max()) or 1.0, float(res.thrust.max()) or 1.0
    blocks = [
        dict(id="feed", name="Feed tank" if blowdown else "Pump feed", col=0, row=0,
             kind="transient" if blowdown else "sssf", shape="tank" if blowdown else "pump", text=feed_text),
        dict(id="valve", name="Valve", col=1, row=0, kind="sssf", shape="valve",
             text=f"ṁ = {res.mdot_in[k]:.2f} kg/s", on=valve_open),
        dict(id="ch", name="Chamber", col=2, row=0, kind="transient", shape="chamber",
             text=f"p = {res.p_c[k]/1e5:.1f} bar<br>T = {res.T_c[k]:.0f} K",
             burn=(res.mdot_in[k] > 0) * res.p_c[k] / p_max if not blowdown else 0.0),
        dict(id="noz", name="Nozzle", col=3, row=0, kind="sssf", shape="nozzle", exit_r=_exit_r(cfg.nozzle),
             text=f"F = {res.thrust[k]/1e3:.2f} kN<br>M<sub>e</sub> = {res.Me[k]:.2f}",
             plume=max(res.thrust[k], 0.0) / f_max),
    ]
    return schematic(blocks, [("feed", "valve"), ("valve", "ch"), ("ch", "noz", "joined")])


def full_schematic(res, k, highlight=None):
    cfg = res.config
    regen = cfg.cooling == "regen"
    s = res.stroke[k]
    p_max, f_max = float(res.p_c.max()) or 1.0, float(res.thrust.max()) or 1.0
    burning = res.mdot_f[k] > 0 and res.mdot_ox[k] > 0
    blocks = [
        dict(id="ft", name="Fuel tank", col=0, row=0, kind="transient", shape="tank", liquid="#f59e0b",
             level=res.m_ft[k] / max(res.m_ft[0], 1e-9), text=f"m = {res.m_ft[k]:.1f} kg"),
        dict(id="fp", name="Fuel pump", col=1, row=0, kind="sssf", shape="pump",
             text=f"→ {cfg.p_fuel_supply/1e5:.0f} bar"),
        dict(id="fv", name="Fuel mixing valve", col=2, row=0, kind="sssf", shape="valve",
             text=f"{100*s*cfg.fuel_valve:.0f}% open<br>ṁ = {res.mdot_f[k]:.2f} kg/s", on=s * cfg.fuel_valve > 0.02),
        dict(id="cj", name="Cooling jacket" if regen else "(no jacket)", col=3, row=0, kind="sssf", shape="jacket",
             active=regen,
             text=(f"Q = {res.Q_regen[k]/1e3:.0f} kW<br>Δp = {res.dp_jacket[k]/1e5:.1f} bar" if regen
                   else "bypassed")),
        dict(id="inj", name="Injector", col=4, row=0, kind="sssf", shape="injector",
             text=f"fuel in at {res.T_fuel_inj[k]:.0f} K<br>O/F = "
                  + (f"{res.of_in[k]:.2f}" if res.of_in[k] == res.of_in[k] else "—")),
        dict(id="ch", name="Chamber", col=5, row=0, kind="transient", shape="chamber",
             text=f"p = {res.p_c[k]/1e5:.1f} bar<br>T = {res.T_c[k]:.0f} K",
             burn=res.p_c[k] / p_max if burning else 0.0),
        dict(id="noz", name="Nozzle", col=6, row=0, kind="sssf", shape="nozzle", exit_r=_exit_r(cfg.nozzle),
             text=f"F = {res.thrust[k]/1e3:.2f} kN<br>M<sub>e</sub> = {res.Me[k]:.2f}",
             plume=max(res.thrust[k], 0.0) / f_max),
        dict(id="ot", name="LOX tank", col=0, row=1, kind="transient", shape="tank", liquid="#60a5fa",
             level=res.m_ot[k] / max(res.m_ot[0], 1e-9), text=f"m = {res.m_ot[k]:.1f} kg"),
        dict(id="op", name="LOX pump", col=1, row=1, kind="sssf", shape="pump",
             text=f"→ {cfg.p_ox_supply/1e5:.0f} bar"),
        dict(id="ov", name="LOX mixing valve", col=2, row=1, kind="sssf", shape="valve",
             text=f"{100*s*cfg.ox_valve:.0f}% open<br>ṁ = {res.mdot_ox[k]:.2f} kg/s", on=s * cfg.ox_valve > 0.02),
    ]
    links = [("ft", "fp"), ("fp", "fv"), ("fv", "cj"), ("cj", "inj"), ("inj", "ch"), ("ch", "noz", "joined"),
             ("ot", "op"), ("op", "ov"), ("ov", "inj", "in2")]
    if highlight:                      # Engine Explorer: emphasise the selected component, fade the rest
        for b in blocks:
            b["hl"] = b["id"] in highlight
            b["dim"] = not b["hl"]
    return schematic(blocks, links)
