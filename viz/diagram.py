"""
2-D system schematic (block diagram).
Transient control volumes are drawn with dashed orange borders, steady-flow (SSSF)
devices with solid blue borders -- the project brief requires the two to be
clearly distinguished.
"""
from __future__ import annotations

import plotly.graph_objects as go

W, H = 1.7, 0.9          # block size
DX, DY = 2.25, 1.35      # grid pitch


def schematic(blocks, links, height=None):
    """
    blocks: list of dicts {id, name, col, row, kind: 'transient'|'sssf', text, on (optional bool)}
    links : list of (from_id, to_id)
    """
    fig = go.Figure()
    pos = {}
    for b in blocks:
        x0, y0 = b["col"] * DX, -b["row"] * DY
        pos[b["id"]] = (x0, y0)
        transient = b["kind"] == "transient"
        fill = "#fde2d4" if transient else "#d6e6fb"
        if "on" in b:
            fill = "#c7f0d8" if b["on"] else "#f6c6c6"
        hl = b.get("hl", False)
        if hl:
            fill = "#fef3c7"
        fig.add_shape(type="rect", x0=x0, x1=x0 + W, y0=y0, y1=y0 + H, fillcolor=fill,
                      opacity=1.0 if (hl or not b.get("dim")) else 0.45,
                      line=dict(dash="dash" if transient else "solid", width=5 if hl else 2,
                                color="#f59e0b" if hl else ("#c0552b" if transient else "#2a5db0")))
        ink = "#0f172a" if not b.get("dim") else "#64748b"      # blocks are pale, so their text is always dark
        fig.add_annotation(x=x0 + W / 2, y=y0 + 0.68, text=f"<b>{b['name']}</b>", showarrow=False,
                           font=dict(size=10.5, color=ink))
        fig.add_annotation(x=x0 + W / 2, y=y0 + 0.25, text=b.get("text", ""), showarrow=False,
                           font=dict(size=9.5, color=ink))
    for a, b in links:
        (xa, ya), (xb, yb) = pos[a], pos[b]
        if abs(ya - yb) < 1e-9:      # same row: straight arrow
            fig.add_annotation(x=xb, y=yb + H / 2, ax=xa + W, ay=ya + H / 2, xref="x", yref="y", axref="x", ayref="y",
                               showarrow=True, arrowhead=3, arrowwidth=2, arrowcolor="#94a3b8", text="")
        else:                        # different row: arrow into the bottom/top edge
            yt = yb if ya < yb else yb + H
            fig.add_annotation(x=xb + W / 2, y=yt, ax=xa + W, ay=ya + H / 2, xref="x", yref="y", axref="x", ayref="y",
                               showarrow=True, arrowhead=3, arrowwidth=2, arrowcolor="#94a3b8", text="")
    cols = max(b["col"] for b in blocks) + 1
    rows = max(b["row"] for b in blocks) + 1
    fig.add_annotation(x=(cols * DX) / 2, y=-(rows - 1) * DY - 0.32, showarrow=False,
                       font=dict(size=10.5, color="#94a3b8"),
                       text="dashed orange = transient control volume · solid blue = steady-flow (SSSF) device")
    fig.update_layout(height=height or (120 + 95 * rows), hovermode=False,
                      xaxis=dict(visible=False, range=[-0.2, cols * DX]),
                      yaxis=dict(visible=False, range=[-(rows - 1) * DY - 0.55, H + 0.15]),
                      margin=dict(l=10, r=10, t=10, b=10))
    return fig


def basic_schematic(res, k):
    cfg = res.config
    valve_open = cfg.valve_open_time <= res.t[k] < cfg.valve_close_time
    blowdown = cfg.feed_mode == "blowdown"
    feed_text = (f"p={res.p_t[k]/1e5:.0f} bar<br>m={res.m_t[k]:.2f} kg" if blowdown else f"T_in={cfg.T_feed:.0f} K")
    blocks = [
        dict(id="feed", name="Feed tank" if blowdown else "Pump feed", col=0, row=0,
             kind="transient" if blowdown else "sssf", text=feed_text),
        dict(id="valve", name="Valve", col=1, row=0, kind="sssf", text=f"ṁ={res.mdot_in[k]:.2f} kg/s", on=valve_open),
        dict(id="ch", name="Chamber", col=2, row=0, kind="transient",
             text=f"p={res.p_c[k]/1e5:.1f} bar<br>T={res.T_c[k]:.0f} K"),
        dict(id="noz", name="Nozzle", col=3, row=0, kind="sssf",
             text=f"F={res.thrust[k]/1e3:.2f} kN<br>Me={res.Me[k]:.2f}"),
    ]
    return schematic(blocks, [("feed", "valve"), ("valve", "ch"), ("ch", "noz")])


def full_schematic(res, k, highlight=None):
    cfg = res.config
    regen = cfg.cooling == "regen"
    s = res.stroke[k]
    blocks = [
        dict(id="ft", name="Fuel tank", col=0, row=0, kind="transient", text=f"m={res.m_ft[k]:.1f} kg"),
        dict(id="fp", name="Fuel pump", col=1, row=0, kind="sssf", text=f"→ {cfg.p_fuel_supply/1e5:.0f} bar"),
        dict(id="fv", name="Fuel mixing<br>valve", col=2, row=0, kind="sssf",
             text=f"{100*s*cfg.fuel_valve:.0f}% open<br>ṁ={res.mdot_f[k]:.2f} kg/s", on=s * cfg.fuel_valve > 0.02),
        dict(id="cj", name="Cooling jacket" if regen else "(no jacket)", col=3, row=0, kind="sssf",
             text=(f"Q={res.Q_regen[k]/1e3:.0f} kW<br>Δp={res.dp_jacket[k]/1e5:.1f} bar" if regen else "bypassed")),
        dict(id="inj", name="Injector", col=4, row=0, kind="sssf",
             text=f"fuel in at {res.T_fuel_inj[k]:.0f} K<br>O/F="
                  + (f"{res.of_in[k]:.2f}" if res.of_in[k] == res.of_in[k] else "—")),
        dict(id="ch", name="Chamber", col=5, row=0, kind="transient",
             text=f"p={res.p_c[k]/1e5:.1f} bar<br>T={res.T_c[k]:.0f} K"),
        dict(id="noz", name="Nozzle", col=6, row=0, kind="sssf",
             text=f"F={res.thrust[k]/1e3:.2f} kN<br>Me={res.Me[k]:.2f}"),
        dict(id="ot", name="LOX tank", col=0, row=1, kind="transient", text=f"m={res.m_ot[k]:.1f} kg"),
        dict(id="op", name="LOX pump", col=1, row=1, kind="sssf", text=f"→ {cfg.p_ox_supply/1e5:.0f} bar"),
        dict(id="ov", name="LOX mixing<br>valve", col=2, row=1, kind="sssf",
             text=f"{100*s*cfg.ox_valve:.0f}% open<br>ṁ={res.mdot_ox[k]:.2f} kg/s", on=s * cfg.ox_valve > 0.02),
    ]
    links = [("ft", "fp"), ("fp", "fv"), ("fv", "cj"), ("cj", "inj"), ("inj", "ch"), ("ch", "noz"),
             ("ot", "op"), ("op", "ov"), ("ov", "inj")]
    if highlight:                      # Engine Explorer: emphasise the selected component, fade the rest
        for b in blocks:
            b["hl"] = b["id"] in highlight
            b["dim"] = not b["hl"]
    return schematic(blocks, links)
