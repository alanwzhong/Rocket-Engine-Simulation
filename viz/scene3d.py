"""
3-D animated engine view (Plotly).

Playback: "Play from start" always runs the whole burn from t = 0; "Resume" continues from the
slider position; the slider scrubs. Frames are spaced by activity, so start-up and shutdown play
in slow motion (the time is shown in the title).

The engine lies on its side with the flow running left -> right (a final rotation, _turn, maps the
build coordinates to the view), seen from the side through a cut-away wedge, with numbered stations
(1 injector, 2 chamber, 3 throat, 4 exit) whose hover cards show live p, T, Mach and velocity, hover
cards on the tanks, pumps, valves and jacket, and animated gauges underneath.

A three-quarter cutaway of the chamber + nozzle is drawn as surfaces of revolution:
  * inner flow surface and the two cut planes ..... colored by local Mach number
  * outer skin ..................................... colored by gas-side wall temperature (full engine)
  * cooling channels on the skin ................... colored by fuel temperature (full engine)
  * exhaust plume .................................. length ~ thrust, shape ~ pe/pa (over/under-expanded)
  * tanks with falling liquid levels, pumps, valves (green = open, red = shut), feed pipes

Animation uses native Plotly frames, so Play / the slider run in the browser and the camera can
be rotated freely while it plays.

Rendering performance
---------------------
Every 3-D frame is a full WebGL redraw, so the per-frame cost decides how smooth playback is:
  * All shaded parts are Mesh3d triangle meshes built from their grids. (Plotly's Surface trace
    re-interpolates every small grid up to ~128 points per side on each update, which made the
    animated surfaces the dominant per-frame cost.) Frames resend only what changes: colour values
    for the gas and wall, vertex positions for the plume and the tank liquid.
  * The live readout (time, pressure, thrust ...) is the slider's current-value label, not the
    figure title: a title change is a layout update, which costs far more than a trace update.
  * Arrays go to the browser as 32-bit floats / ints to keep the figure payload small.

Tanks, pumps, valves and pipes are symbolic (not to scale); the chamber/nozzle contour is to scale.
"""
from __future__ import annotations

import math
import numpy as np
import plotly.graph_objects as go

from core.nozzle import nozzle_profile
from core.cooling import chamber_length

NX, NPHI = 48, 20
CUT = 4.0 * np.pi / 3.0                           # revolve 240 deg; a 120 deg wedge is cut away
PHI0 = np.pi / 3.0                                # the removed wedge (300 deg -> 60 deg) faces the camera
PHI = np.linspace(PHI0, PHI0 + CUT, NPHI)
U0 = (math.cos(PHI0), math.sin(PHI0))             # first cut plane
U1 = (math.cos(PHI0 + CUT), math.sin(PHI0 + CUT))  # second cut plane
GREY, STEEL = "#8a8f98", "#5b6068"
PLUME = [[0.0, "rgb(255,250,220)"], [0.25, "rgb(255,214,102)"], [0.6, "rgb(250,130,40)"], [1.0, "rgb(150,40,20)"]]
SOLID_LIGHT = dict(ambient=0.7, diffuse=0.6, specular=0.2)

# Text in the 3-D scene: one family, three fixed sizes. Text re-sent in animation frames must carry its font
# again, otherwise Plotly falls back to its default size for 3-D text and labels jump between sizes.
FONT = "Inter, Source Sans Pro, Segoe UI, Helvetica Neue, Arial, sans-serif"
NAME_FONT = dict(family=FONT, size=15, color="#e2e8f0")     # part names
VALUE_FONT = dict(family=FONT, size=18, color="#f8fafc")    # live values on the engine
STATION_FONT = dict(family=FONT, size=14, color="#0f172a")  # numbers inside the station markers

N_FRAMES = 140         # requested animation frames (duplicates in the fast start-up merge: ~100 distinct)
FRAME_MS = 35          # pause between frames during playback (each frame also takes its own render time)
DOT_STEP = 0.12        # flow dots advance this fraction of their spacing per frame (small = smooth motion)


def _f32(a):
    return np.asarray(a, dtype=np.float32).ravel()


def _faces(nr, nc):
    """Triangle indices (i, j, k) for an nr x nc grid of vertices stored row by row."""
    a, b = np.meshgrid(np.arange(nr - 1), np.arange(nc - 1), indexing="ij")
    p = (a * nc + b).ravel()
    return (np.concatenate([p, p + 1]).astype(np.int32), np.concatenate([p + 1, p + nc + 1]).astype(np.int32),
            np.concatenate([p + nc, p + nc]).astype(np.int32))


def _mesh(X, Y, Z, intensity=None, color=None, **kw):
    """A gridded surface as a Mesh3d: colour by per-vertex `intensity` (with a colorscale) or one solid `color`."""
    i, j, k = _faces(*np.shape(X))
    m = dict(x=_f32(X), y=_f32(Y), z=_f32(Z), i=i, j=j, k=k, flatshading=False)
    if intensity is not None:
        m["intensity"] = _f32(intensity)
    else:
        m.update(color=color, hoverinfo="skip")
    m.update(kw)
    return go.Mesh3d(**m)


def _revolve(x, r, phi=PHI):
    X = np.outer(r, np.cos(phi))
    Y = np.outer(r, np.sin(phi))
    Z = np.outer(-np.asarray(x), np.ones_like(phi))
    return X, Y, Z


def _cyl(xc, yc, z0, z1, rad, n=24):
    """Vertical cylinder side wall."""
    ph = np.linspace(0, 2 * np.pi, n)
    X = np.vstack([xc + rad * np.cos(ph)] * 2)
    Y = np.vstack([yc + rad * np.sin(ph)] * 2)
    Z = np.vstack([np.full(n, z0), np.full(n, z1)])
    return X, Y, Z


def _solid(X, Y, Z, color, opacity=1.0, name=""):
    return _mesh(X, Y, Z, color=color, opacity=opacity, name=name, lighting=SOLID_LIGHT)


def _plume_xyz(x_exit, re, thrust_frac, pe, pa, supersonic, flowing, ns=18, nphi=24):
    s = np.linspace(0, 1, ns)
    ph = np.linspace(0, 2 * np.pi, nphi)
    if not flowing or thrust_frac <= 1e-4:
        L, k = 1e-4 * re, 0.0
    else:
        L = re * (1.5 + 3.5 * math.sqrt(min(thrust_frac, 1.0))) * (1.0 if supersonic else 0.35)
        if pa <= 0:
            k = 1.6                                   # vacuum: plume billows out
        else:
            k = float(np.clip(0.9 * math.log(max(pe, 1.0) / pa), -0.45, 1.6)) if supersonic else 0.0
    rp = re * (1.0 + 2.0 * k * s) * (1.0 - s) ** 0.8
    rp = np.maximum(rp, 0.0)
    X = np.outer(rp, np.cos(ph)); Y = np.outer(rp, np.sin(ph))
    Z = np.outer(-(x_exit + s * L), np.ones_like(ph))
    return X, Y, Z, np.outer(s, np.ones_like(ph))


def build_scene(res, n_frames=N_FRAMES, height=900):
    """Animated 3-D figure for a basic SimResult or a FullEngineResult."""
    cfg = res.config
    full = getattr(res, "kind", "basic") == "full"
    geom = cfg.nozzle
    Lc = chamber_length(geom, cfg.chamber_volume)
    if not full:   # basic lab: the chamber is just a volume, so draw a compact one
        Lc = min(Lc, 1.2 * geom.throat_diameter * math.sqrt(geom.contraction_ratio))
    pa = res.pa                                       # back pressure per output time (changes in a climb)
    regen = full and cfg.cooling == "regen"

    # ---------------- frames to show ----------------
    n = res.t.size
    k_show = int(res.steady_index()) if full else int(np.argmax(res.thrust))
    # Frames are spread by "how much is happening", not evenly in time: start-up and shutdown last only
    # milliseconds, so they get slow-motion coverage, while the steady burn still gets a share.
    act = np.abs(np.diff(res.p_c)) / max(float(res.p_c.max()), 1.0) + np.abs(np.diff(res.thrust)) / max(float(res.thrust.max()), 1e-9)
    prog = 0.45 * (res.t - res.t[0]) / (res.t[-1] - res.t[0]) + 0.55 * np.concatenate([[0.0], np.cumsum(act)]) / max(float(act.sum()), 1e-12)
    idx = sorted(set(np.searchsorted(prog, np.linspace(0, prog[-1], n_frames)).clip(0, n - 1).tolist() + [k_show]))
    F_max = max(float(res.thrust.max()), 1e-9)

    def gas_at(k):
        return res.gases[k] if full else cfg.gas

    profs = {k: nozzle_profile(res.p_c[k], res.T_c[k], pa[k], gas_at(k), geom, n=NX, chamber_length=Lc) for k in idx}
    x = np.array(profs[idx[0]]["x"]); r = np.array(profs[idx[0]]["r"])
    rt, rc, re = geom.throat_diameter / 2, r[0], r[-1]
    x_inj, x_exit = x[0], x[-1]
    skin = max(0.10 * rt, 0.004)                      # drawn wall thickness
    r_out = r + skin
    M_max = max(3.0, max(max(p["M"]) for p in profs.values()))

    # ---------------- static + dynamic traces ----------------
    traces, dyn = [], {}

    def add(tr, key=None):
        if key:
            dyn[key] = len(traces)
        traces.append(tr)

    # inner flow surface (Mach)
    Xi, Yi, Zi = _revolve(x, r)
    mach0 = np.array(profs[k_show]["M"])
    add(_mesh(Xi, Yi, Zi, intensity=np.outer(mach0, np.ones(NPHI)), colorscale="Turbo",
              cmin=0, cmax=M_max, name="Gas", showscale=True,
              colorbar=dict(title=dict(text="Mach", side="top"), len=0.30, y=0.84, x=1.0, thickness=14),
              hovertemplate="Gas Mach %{intensity:.2f}<extra></extra>",
              lighting=dict(ambient=0.85, diffuse=0.4)), "flow")
    # the two cut planes folded into one sheet: wall -> axis -> wall
    Xp = np.column_stack([U1[0] * r, np.zeros(NX), U0[0] * r])
    Yp = np.column_stack([U1[1] * r, np.zeros(NX), U0[1] * r])
    Zp = np.column_stack([-x, -x, -x])
    add(_mesh(Xp, Yp, Zp, intensity=np.outer(mach0, np.ones(3)), colorscale="Turbo",
              cmin=0, cmax=M_max, showscale=False, name="Gas",
              hovertemplate="Gas Mach %{intensity:.2f}<extra></extra>",
              lighting=dict(ambient=1.0, diffuse=0.0)), "plane")

    # outer skin
    Xo, Yo, Zo = _revolve(x, r_out)
    if full:
        T_lo = min(cfg.propellant.fuel.T_tank, 250.0)
        twg = lambda k: np.interp(x, res.jackets[k].x, res.jackets[k].T_wg)
        T_hi = max(1.15 * cfg.jacket.T_wall_limit, 1.05 * float(twg(k_show).max()))
        add(_mesh(Xo, Yo, Zo, intensity=np.outer(twg(k_show), np.ones(NPHI)), colorscale="Inferno",
                  cmin=T_lo, cmax=T_hi, name="Wall", showscale=True,
                  colorbar=dict(title=dict(text="Wall T [K]", side="top"), len=0.30, y=0.50, x=1.0, thickness=14),
                  hovertemplate="Gas-side wall %{intensity:.0f} K<extra></extra>",
                  lighting=dict(ambient=0.8, diffuse=0.5)), "skin")
    else:
        add(_solid(Xo, Yo, Zo, GREY, name="Wall"))
    # wall cut faces
    for cx, cy in (U0, U1):
        add(_solid(np.column_stack([cx * r, cx * r_out]), np.column_stack([cy * r, cy * r_out]),
                   np.column_stack([-x, -x]), STEEL))
    # injector head (flat disk closing the chamber)
    rho = np.linspace(0, rc + skin, 4)
    add(_solid(np.outer(rho, np.cos(PHI)), np.outer(rho, np.sin(PHI)), np.full((4, NPHI), -x_inj), STEEL,
               name="Injector"))

    # cooling channels drawn on the skin
    if regen:
        n_draw = 13
        ph_c = np.linspace(PHI0 + 0.05, PHI0 + CUT - 0.05, n_draw)
        rr = r_out * 1.012
        cx_, cy_, cz_ = [], [], []
        for ph in ph_c:
            cx_ += list(rr * np.cos(ph)) + [None]; cy_ += list(rr * np.sin(ph)) + [None]; cz_ += list(-x) + [None]
        tcool = lambda k: np.tile(np.append(np.interp(x, res.jackets[k].x, res.jackets[k].T_cool), np.nan), n_draw)
        Tc_lo = cfg.propellant.fuel.T_tank
        Tc_hi = max(cfg.propellant.fuel.T_limit, 1.05 * float(np.nanmax(tcool(k_show))))
        add(go.Scatter3d(x=cx_, y=cy_, z=cz_, mode="lines", name="Cooling channels",
                         line=dict(width=5, color=tcool(k_show), colorscale="RdBu_r", cmin=Tc_lo, cmax=Tc_hi,
                                   colorbar=dict(title=dict(text="Fuel in jacket [K]", side="top"), len=0.30, y=0.16,
                                                 x=1.0, thickness=14)),
                         hovertemplate="Coolant %{line.color:.0f} K<extra></extra>"), "chan")

    # plume
    def plume(k):
        return _plume_xyz(x_exit, re, res.thrust[k] / F_max, res.pe[k], pa[k], res.Me[k] > 1.0, res.mdot_out[k] > 0)
    Xq, Yq, Zq, Sq = plume(k_show)
    add(_mesh(Xq, Yq, Zq, intensity=Sq, colorscale=PLUME, cmin=0, cmax=1, showscale=False,
              opacity=0.55, hoverinfo="skip", name="Exhaust", lighting=dict(ambient=1.0, diffuse=0.0)), "plume")

    # ---------------- feed system (symbolic) ----------------
    z_top = -x_inj
    labels = dict(x=[], y=[], z=[], text=[], pos=[])

    def label(xx, yy, zz, text, pos="middle right"):
        labels["x"].append(xx); labels["y"].append(yy); labels["z"].append(zz)
        labels["text"].append(text); labels["pos"].append(pos)

    pipes = []       # (xs, ys, zs, color)
    r_big = max(rc, re) + skin
    tank_r, tank_h, gap = 1.0 * rc, 2.1 * rc, 2.5 * rc
    z_t0 = z_top + gap
    valve_pts, tank_defs = [], []
    a_t = 1.55 * rc                                   # tank offset; +y is screen-right for the default camera
    if full:
        tank_defs = [("fuel", 0.0, a_t, "#d9822b", res.m_ft / cfg.m_fuel_tank0, cfg.propellant.fuel.name + " tank"),
                     ("ox", 0.0, -a_t, "#4aa3df", res.m_ot / cfg.m_ox_tank0, "LOX tank")]
        z_pump, z_valve = z_top + 0.68 * gap, z_top + 0.36 * gap
        # LOX: tank -> pump -> valve -> injector dome
        pipes.append(([0, 0, 0, 0, 0], [-a_t, -a_t, -a_t, 0.0, 0.0],
                      [z_t0, z_pump, z_valve, z_top + 0.14 * gap, z_top], "#4aa3df"))
        valve_pts.append((0.0, -a_t, z_valve, "ox"))
        if regen:
            # fuel: tank -> pump -> valve -> down the outside -> inlet manifold ring at the nozzle exit
            ph_p = math.radians(62.0)
            Rp = 1.22 * r_big
            px, py = Rp * math.cos(ph_p), Rp * math.sin(ph_p)
            mx, my = (re + skin) * 1.03 * math.cos(ph_p), (re + skin) * 1.03 * math.sin(ph_p)
            pipes.append(([0, 0, 0, px, px, mx], [a_t, a_t, a_t, py, py, my],
                          [z_t0, z_pump, z_valve, z_top + 0.05 * gap, -x_exit, -x_exit], "#d9822b"))
            ring = np.linspace(PHI0, PHI0 + CUT, 50)
            pipes.append(((re + skin) * 1.03 * np.cos(ring), (re + skin) * 1.03 * np.sin(ring),
                          np.full(50, -x_exit), "#d9822b"))
        else:
            pipes.append(([0, 0, 0, 0, 0], [a_t, a_t, a_t, 0.0, 0.0],
                          [z_t0, z_pump, z_valve, z_top + 0.22 * gap, z_top], "#d9822b"))
        valve_pts.append((0.0, a_t, z_valve, "fuel"))
        up, dn = a_t + 0.32 * rc, -a_t - 0.32 * rc
        label(0.0, up, z_pump, "pump", "top left"); label(0.0, dn, z_pump, "pump", "bottom left")
        label(0.0, up, z_valve, "valve", "top right"); label(0.0, dn, z_valve, "valve", "bottom right")
        add(go.Scatter3d(x=[0, 0], y=[a_t, -a_t], z=[z_pump, z_pump], mode="markers", name="Pumps",
                         marker=dict(size=9, color="#94a3b8", symbol="circle"), hoverinfo="skip"))
    elif cfg.feed_mode == "blowdown":
        tank_defs = [("gas", 0.0, 0.0, "#7fb3d5", res.p_t / max(float(res.p_t[0]), 1e-9), "gas tank (level = pressure)")]
        z_valve = z_top + 0.45 * gap
        pipes.append(([0, 0], [0, 0], [z_t0, z_top], "#7fb3d5"))
        valve_pts.append((0.0, 0.0, z_valve, "gas"))
        label(0.0, 0.3 * rc, z_valve, "valve", "top center")
    else:
        pipes.append(([0, 0], [0, 0], [z_top + 0.7 * gap, z_top], "#d9822b"))
        label(0.0, 0.3 * rc, z_top + 0.7 * gap, "propellant in", "top center")

    # all pipes in one trace (one draw call); per-vertex colours, None breaks the line between pipes
    px_, py_, pz_, pc_ = [], [], [], []
    for xs, ys, zs, col in pipes:
        px_ += list(xs) + [None]; py_ += list(ys) + [None]; pz_ += list(zs) + [None]
        pc_ += [col] * len(xs) + [col]
    if pipes:
        add(go.Scatter3d(x=px_, y=py_, z=pz_, mode="lines", line=dict(width=9, color=pc_),
                         hoverinfo="skip", showlegend=False))

    # tanks: wireframe shell + liquid column that drains
    def level_surface(xc, yc, frac):
        return _cyl(xc, yc, z_t0, z_t0 + max(float(frac), 0.002) * tank_h, 0.93 * tank_r, n=20)

    wx, wy, wz = [], [], []
    for key, xc, yc, col, frac, nm in tank_defs:
        # tank shell as a light wireframe (cheap to draw: translucent surfaces slow the animation down)
        ph_w = np.linspace(0, 2 * np.pi, 40)
        for zz in (z_t0, z_t0 + tank_h):
            wx += list(xc + tank_r * np.cos(ph_w)) + [None]; wy += list(yc + tank_r * np.sin(ph_w)) + [None]
            wz += [zz] * 40 + [None]
        for ph in np.linspace(0, 2 * np.pi, 9)[:-1]:
            wx += [xc + tank_r * np.cos(ph)] * 2 + [None]; wy += [yc + tank_r * np.sin(ph)] * 2 + [None]
            wz += [z_t0, z_t0 + tank_h, None]
        add(_solid(*level_surface(xc, yc, frac[k_show]), col, opacity=0.9, name=nm), "lvl_" + key)
        label(xc, yc + 1.25 * tank_r * (1 if yc >= 0 else -1), z_t0 + 0.5 * tank_h, nm,
              "top center" if yc >= 0 else "bottom center")
    if tank_defs:
        add(go.Scatter3d(x=wx, y=wy, z=wz, mode="lines", line=dict(width=2, color="#64748b"), hoverinfo="skip",
                         showlegend=False))

    # valves
    def valve_colors(k):
        if full:
            s = res.stroke[k]
            op = {"fuel": s * cfg.fuel_valve, "ox": s * cfg.ox_valve}
        else:
            op = {"gas": float(cfg.valve_open_time <= res.t[k] < cfg.valve_close_time) * cfg.throttle}
        return ["#27ae60" if op[v[3]] > 0.02 else "#c0392b" for v in valve_pts]

    if valve_pts:
        add(go.Scatter3d(x=[v[0] for v in valve_pts], y=[v[1] for v in valve_pts], z=[v[2] for v in valve_pts],
                         mode="markers", name="Valves",
                         marker=dict(size=10, symbol="diamond", color=valve_colors(k_show),
                                     line=dict(color="#222", width=1)), hoverinfo="skip"), "valves")

    # component names under the engine (old -y is "down" once the scene is turned horizontal)
    x_conv = float(x[np.argmax(r < rc * 0.995)]) if np.any(r < rc * 0.995) else 0.5 * x_inj
    for rad, zz, text in ((rt, 0.0, "throat"), (0.5 * (rt + re), -0.6 * x_exit, "nozzle")):
        label(0.0, -1.18 * (max(rad, rt) + skin) - 0.15 * rc, zz, text, "bottom center")
    add(go.Scatter3d(x=labels["x"], y=labels["y"], z=labels["z"], text=labels["text"], mode="text",
                     textposition=labels["pos"], textfont=NAME_FONT,
                     hoverinfo="skip", showlegend=False))

    # live labels on the engine itself (updated every frame): chamber gas temperature under the chamber,
    # and the nozzle's flow regime with exit Mach and pe/pa at the exit
    def live_text(k):
        flowing = res.mdot_out[k] > 0
        # the Basic Lab already has a chamber-temperature gauge, so only the full engine shows it here
        chamber = (f"combustion chamber<br><b>T<sub>c</sub> = {res.T_c[k]:.0f} K</b>" if full
                   else "combustion chamber")
        if not flowing:
            return [chamber, "<b>NO FLOW</b>"]
        regime = res.regime[k].split(" (")[0].upper()
        ratio = "vacuum" if pa[k] <= 0 else f"p<sub>e</sub>/p<sub>a</sub> = {res.pe[k]/pa[k]:.2f}"
        return [chamber, f"<b>{regime}</b><br>M<sub>e</sub> = {res.Me[k]:.2f} · {ratio}"]

    # Changing 3-D text is expensive: Plotly re-triangulates every glyph whenever a text trace changes, which made
    # each frame spike to ~85 ms. So this trace only marks WHERE the live values go (invisible, never updated);
    # player_html draws the values as HTML labels projected onto these points.
    add(go.Scatter3d(x=[0.0, 0.0], y=[-1.18 * (rc + skin) - 0.15 * rc, -(re + skin) - 0.55 * rc],
                     z=[-(x_inj + 0.6 * (x_conv - x_inj)), -(x_exit + 0.35 * re)], mode="markers",
                     marker=dict(size=1, opacity=0.0), hoverinfo="skip", showlegend=False, name="live"), "live")

    # ---------------- numbered stations with hover cards ----------------
    # 1 injector face · 2 end of the chamber · 3 throat · 4 nozzle exit. Hover text is refreshed every frame.
    st_x = [x_inj, x_inj + 0.5 * (x_conv - x_inj), 0.0, x_exit]
    st_y = 1.30 * r_big + 0.25 * rc
    st_idx = [int(np.argmin(np.abs(x - xs))) for xs in st_x]

    def choked(k):
        return res.mdot_out[k] > 0 and not res.regime[k].startswith(("Subsonic", "No flow"))

    def state(k, i):
        """Static p, T, Mach and velocity at grid point i; the throat uses the exact critical state when choked."""
        g = gas_at(k)
        if i == st_idx[2] and choked(k):
            gm = g.gamma
            M, T = 1.0, res.T_c[k] * 2.0 / (gm + 1.0)
            p_ = res.p_c[k] * (2.0 / (gm + 1.0)) ** (gm / (gm - 1.0))
            return M, p_, T, math.sqrt(gm * g.R * T)
        pr = profs[k]
        M = pr["M"][i]
        T = pr["T_T0"][i] * res.T_c[k]
        return M, pr["p_p0"][i] * res.p_c[k], T, M * math.sqrt(g.gamma * g.R * max(T, 1.0))

    def station_cards(k):
        fl = res.mdot_out[k] > 0
        def line(i):
            M, p_, T, V = state(k, st_idx[i])
            return f"p {p_/1e5:.2f} bar · T {T:.0f} K<br>Mach {M:.2f} · V {V:.0f} m/s"
        inflow = (f"O/F {res.of_in[k]:.2f} · " if full and np.isfinite(res.of_in[k]) else "") + \
                 f"ṁ in {res.mdot_in[k]:.2f} kg/s"
        exit_ = (f"{res.regime[k]}<br>M<sub>e</sub> = {res.Me[k]:.2f} · p<sub>e</sub> = {res.pe[k]/1e5:.3f} bar vs "
                 f"p<sub>a</sub> = {pa[k]/1e5:.3f} bar"
                 f"<br>thrust {res.thrust[k]/1e3:.2f} kN · Isp {res.isp[k]:.0f} s") if fl else "no flow"
        return [
            f"<b>① Injector face</b> (SSSF)<br>propellant enters the chamber and burns<br>{inflow}<br>{line(0)}",
            f"<b>② Combustion chamber</b> (transient control volume)<br>stores gas: fills at start-up, empties at "
            f"shutdown<br>gas stored {res.m_c[k]*1000:.1f} g · L* {cfg.chamber_volume/geom.At:.2f} m<br>{line(1)}",
            f"<b>③ Throat</b> (narrowest point)<br>" + ("flow reaches Mach 1: choked<br>" if choked(k)
                                                       else "not choked<br>")
            + f"ṁ {res.mdot_out[k]:.2f} kg/s<br>{line(2)}",
            f"<b>④ Nozzle exit</b> (SSSF: expands the gas)<br>{exit_}",
        ]

    add(go.Scatter3d(x=[0.0] * 4, y=[st_y] * 4, z=[-v for v in st_x], mode="markers+text", text=["1", "2", "3", "4"],
                     textfont=STATION_FONT, textposition="middle center",
                     marker=dict(size=17, color="#f8fafc", line=dict(color="#0f172a", width=2)),
                     hoverinfo="skip", name="Station numbers"))         # static: never re-sent in frames
    add(go.Scatter3d(x=[0.0] * 4, y=[st_y] * 4, z=[-v for v in st_x], mode="markers",
                     marker=dict(size=22, color="#ffffff", opacity=0.01),
                     hovertext=station_cards(k_show), hoverinfo="text", name="Stations"), "stations")
    # dotted guide lines from each station marker down to the engine wall
    gx, gy, gz = [], [], []
    for xs, i in zip(st_x, st_idx):
        gx += [0.0, 0.0, None]; gy += [st_y, r_out[i] * U0[1] + 0.0, None]; gz += [-xs, -xs, None]
    add(go.Scatter3d(x=gx, y=gy, z=gz, mode="lines", line=dict(color="#94a3b8", width=2, dash="dot"),
                     hoverinfo="skip", showlegend=False))

    # component cards (tanks, pumps, valves, jacket): small info markers with hover text
    from core.flow_devices import pump_power as _pump_power
    info_pts, info_names = [], []
    if full:
        fuel, ox = cfg.propellant.fuel, cfg.propellant.ox
        for key_, xc, yc, col, frac, nm in tank_defs:
            info_pts.append((xc, yc, z_t0 + 0.5 * tank_h)); info_names.append("tank_" + key_)
        info_pts += [(0.0, a_t, z_pump), (0.0, -a_t, z_pump), (0.0, a_t, z_valve), (0.0, -a_t, z_valve)]
        info_names += ["pump_fuel", "pump_ox", "valve_fuel", "valve_ox"]
        if regen:
            info_pts.append((mx, my, -x_exit)); info_names.append("jacket")
    elif cfg.feed_mode == "blowdown":
        info_pts += [(0.0, 0.0, z_t0 + 0.5 * tank_h), (0.0, 0.0, z_valve)]; info_names += ["tank_gas", "valve_gas"]

    def info_cards(k):
        out = []
        for nm in info_names:
            if nm == "tank_fuel":
                out.append(f"<b>{cfg.propellant.fuel.name} tank</b> (transient CV)<br>{res.m_ft[k]:.1f} of "
                           f"{cfg.m_fuel_tank0:.0f} kg left")
            elif nm == "tank_ox":
                out.append(f"<b>LOX tank</b> (transient CV)<br>{res.m_ot[k]:.1f} of {cfg.m_ox_tank0:.0f} kg left")
            elif nm in ("pump_fuel", "pump_ox"):
                f_ = nm == "pump_fuel"
                liq, m_, p_out = (fuel, res.mdot_f[k], cfg.p_fuel_supply) if f_ else (ox, res.mdot_ox[k], cfg.p_ox_supply)
                W = _pump_power(m_, 3e5, p_out, liq.rho, cfg.pump_efficiency)
                out.append(f"<b>{'Fuel' if f_ else 'LOX'} pump</b> (SSSF)<br>3 → {p_out/1e5:.0f} bar · "
                           f"ṁ {m_:.2f} kg/s<br>shaft power {W/1e3:.1f} kW")
            elif nm in ("valve_fuel", "valve_ox"):
                f_ = nm == "valve_fuel"
                opening = res.stroke[k] * (cfg.fuel_valve if f_ else cfg.ox_valve)
                out.append(f"<b>{'Fuel' if f_ else 'LOX'} mixing valve</b> (SSSF)<br>opening {100*opening:.0f}% · "
                           f"ṁ {(res.mdot_f if f_ else res.mdot_ox)[k]:.2f} kg/s")
            elif nm == "jacket":
                js = res.jackets[k]
                out.append(f"<b>Cooling jacket</b> (SSSF heat exchanger)<br>heat to fuel {res.Q_regen[k]/1e3:.0f} kW"
                           f"<br>fuel {cfg.propellant.fuel.T_tank:.0f} → {res.T_fuel_inj[k]:.0f} K · "
                           f"Δp {res.dp_jacket[k]/1e5:.1f} bar<br>hottest wall {res.T_wg_max[k]:.0f} K "
                           f"(limit {cfg.jacket.T_wall_limit:.0f} K)")
            elif nm == "tank_gas":
                out.append(f"<b>Gas tank</b> (transient CV)<br>p {res.p_t[k]/1e5:.1f} bar · T {res.T_t[k]:.0f} K"
                           f"<br>{res.m_t[k]:.3f} kg left")
            elif nm == "valve_gas":
                out.append(f"<b>Valve</b> (SSSF)<br>ṁ {res.mdot_in[k]:.3f} kg/s")
        return out

    if info_pts:
        add(go.Scatter3d(x=[q[0] for q in info_pts], y=[q[1] for q in info_pts], z=[q[2] for q in info_pts],
                         mode="markers", marker=dict(size=7, color="#38bdf8", symbol="circle",
                                                     line=dict(color="#0f172a", width=1)),
                         hovertext=info_cards(k_show), hoverinfo="text", name="Components"), "info")

    # ---------------- moving flow markers ----------------
    # Dots that travel along the pipes, up the cooling channels and down through the nozzle whenever
    # something is flowing, so the steady burn is visibly "alive". Their speed is symbolic.
    def along(poly, fracs):
        """Points at arclength fractions `fracs` of a polyline given as (xs, ys, zs)."""
        P = np.column_stack([np.asarray(c, float) for c in poly])
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        s_cum = np.concatenate([[0.0], np.cumsum(seg)])
        tgt = np.asarray(fracs) * s_cum[-1]
        return [np.interp(tgt, s_cum, P[:, i]) for i in range(3)]

    liquid_paths = []      # (polyline, which flow gates it, number of dots)
    for (xs, ys, zs, col) in pipes:
        liquid_paths.append(((xs, ys, zs), "ox" if col == "#4aa3df" else ("gas" if col == "#7fb3d5" else "fuel"),
                             6 if len(xs) < 10 else 10))
    if regen:
        for ph in ph_c[::3]:   # coolant climbs from the nozzle exit to the injector
            liquid_paths.append(((rr[::-1] * 1.02 * np.cos(ph), rr[::-1] * 1.02 * np.sin(ph), -x[::-1]), "fuel", 7))

    def flow_on(k):
        if full:
            return {"fuel": res.mdot_f[k] > 1e-6, "ox": res.mdot_ox[k] > 1e-6}
        on = res.mdot_in[k] > 1e-9
        return {"fuel": on, "ox": on, "gas": on}

    def liquid_dots(k, phase):
        on = flow_on(k)
        X, Y, Z, C = [], [], [], []
        for poly, kind, nd in liquid_paths:
            if not on.get(kind, False):
                continue
            px, py, pz = along(poly, (np.arange(nd) + phase) / nd)
            X += list(px); Y += list(py); Z += list(pz)
            C += ["#e3f2fd" if kind in ("ox", "gas") else "#ffe0b2"] * nd
        return (X or [None]), (Y or [None]), (Z or [None]), (C or ["#ffffff"])

    x_far = x_exit + 2.2 * re
    def gas_dots(k, phase):
        if res.mdot_out[k] <= 0:
            return [None], [None], [None]
        u = (np.arange(9) + phase) / 9
        xs_ = x_inj + (x_far - x_inj) * u ** 2.0            # equal time steps -> wider spacing where the gas is fast
        r_loc = np.interp(xs_, x, r, right=re)
        X, Y, Z = [], [], []
        for frac in (0.25, 0.55, 0.82):
            for cx_dir, cy_dir in (U0, U1):                   # both cut planes
                X += list(cx_dir * frac * r_loc)
                Y += list(cy_dir * frac * r_loc); Z += list(-xs_)
        return X, Y, Z

    lx0, ly0, lz0, lc0 = liquid_dots(k_show, 0.0)
    add(go.Scatter3d(x=lx0, y=ly0, z=lz0, mode="markers", hoverinfo="skip", name="Liquid flow",
                     marker=dict(size=4, color=lc0, line=dict(color="#37474f", width=1))), "ldots")
    gx0, gy0, gz0 = gas_dots(k_show, 0.0)
    add(go.Scatter3d(x=gx0, y=gy0, z=gz0, mode="markers", hoverinfo="skip", name="Gas flow",
                     marker=dict(size=3, color="#ffffff", line=dict(color="#263238", width=1))), "gdots")

    # ---------------- frames ----------------
    def readout(k):
        """Live numbers for frame k, shown as the slider's current value (cheap to update, unlike the title)."""
        # thrust, chamber pressure, Isp, wall and O/F are on the gauges; regime and gas T are on the engine
        sep = "   ·   "
        parts = [f"<b>t = {res.t[k]:.3f} s</b>"]
        if getattr(cfg, "climb", None):
            parts.append(f"altitude {res.altitude[k]/1000:.1f} km (p<sub>a</sub> = {res.pa[k]/1e5:.3f} bar)")
        if full:
            parts.append(f"fuel into injector {res.T_fuel_inj[k]:.0f} K" if res.mdot_in[k] > 1e-9
                         else "valves closed")
        else:
            parts.append("valve open" if cfg.valve_open_time <= res.t[k] < cfg.valve_close_time else "valve closed")
        return sep.join(parts)

    # ---------------- gauges (animated with the scene) ----------------
    gauges = _gauge_specs(res, full)
    g_first = len(traces)
    for n_g, gs in enumerate(gauges):
        w = 1.0 / len(gauges)
        traces.append(go.Indicator(
            mode="gauge+number", value=gs["value"](k_show), domain=dict(x=[n_g * w + 0.02, (n_g + 1) * w - 0.02],
                                                                        y=[0.0, 0.21]),
            title=dict(text=gs["title"], font=dict(size=15, color="#e2e8f0")),
            number=dict(font=dict(size=34, color="#f8fafc"), valueformat=gs["fmt"]),
            gauge=dict(axis=dict(range=[0, gs["max"]], tickfont=dict(size=13, color="#cbd5e1"), nticks=4,
                                 tickcolor="#64748b", tickwidth=1),
                       bar=dict(color=gs["color"], thickness=0.3), bgcolor="#1e293b", borderwidth=0,
                       threshold=dict(line=dict(color="#ef4444", width=3), thickness=0.8, value=gs["limit"])
                       if gs.get("limit") else None)))

    frames = []
    live_values = {str(k): live_text(k) for k in idx}
    for n_f, k in enumerate(idx):
        phase = (n_f * DOT_STEP) % 1.0
        m = np.array(profs[k]["M"])
        data, tr = [], []
        data.append(go.Mesh3d(intensity=_f32(np.outer(m, np.ones(NPHI))))); tr.append(dyn["flow"])
        data.append(go.Mesh3d(intensity=_f32(np.outer(m, np.ones(3))))); tr.append(dyn["plane"])
        if "skin" in dyn:
            data.append(go.Mesh3d(intensity=_f32(np.outer(twg(k), np.ones(NPHI))))); tr.append(dyn["skin"])
        if "chan" in dyn:
            data.append(go.Scatter3d(line=dict(color=_f32(tcool(k))))); tr.append(dyn["chan"])
        Xq, Yq, Zq, _ = plume(k)
        data.append(go.Mesh3d(x=_f32(Xq), y=_f32(Yq), z=_f32(Zq))); tr.append(dyn["plume"])
        for key, xc, yc, col, frac, nm in tank_defs:
            Xl, Yl, Zl = level_surface(xc, yc, frac[k])
            data.append(go.Mesh3d(x=_f32(Xl), y=_f32(Yl), z=_f32(Zl))); tr.append(dyn["lvl_" + key])
        if "valves" in dyn:
            data.append(go.Scatter3d(marker=dict(color=valve_colors(k)))); tr.append(dyn["valves"])
        lx_, ly_, lz_, lc_ = liquid_dots(k, phase)
        data.append(go.Scatter3d(x=lx_, y=ly_, z=lz_, marker=dict(color=lc_))); tr.append(dyn["ldots"])
        gx_, gy_, gz_ = gas_dots(k, phase)
        data.append(go.Scatter3d(x=gx_, y=gy_, z=gz_)); tr.append(dyn["gdots"])
        data.append(go.Scatter3d(hovertext=station_cards(k))); tr.append(dyn["stations"])
        if "info" in dyn:
            data.append(go.Scatter3d(hovertext=info_cards(k))); tr.append(dyn["info"])
        for n_g, gs in enumerate(gauges):
            data.append(go.Indicator(value=gs["value"](k))); tr.append(g_first + n_g)
        frames.append(go.Frame(name=str(k), data=[_turn(d) for d in data], traces=tr))

    # ---------------- layout: engine lying horizontally, flow left -> right ----------------
    traces = [_turn(t) for t in traces]
    z_min = -(x_exit + re * 5.2)
    z_max = (z_t0 + tank_h * 1.15) if tank_defs else (z_top + gap)
    half = max(re * 1.9, 1.35 * r_big + 0.6 * rc, (a_t + tank_r) * 1.15 if full else tank_r * 1.3)
    L = z_max - z_min                                 # axial extent (new x)
    w = 2 * half
    axis = dict(visible=False, showbackground=False)
    bg = "#0b1220"
    fig = go.Figure(data=traces, frames=frames)
    play = dict(frame=dict(duration=FRAME_MS, redraw=True), mode="immediate", transition=dict(duration=0))
    fig.update_layout(
        height=height, margin=dict(l=0, r=0, t=40, b=140), paper_bgcolor=bg, hovermode="closest",
        font=dict(color="#e2e8f0"),
        title=dict(text=("Full engine" if full else "Chamber + nozzle")
                   + " · side cutaway (drag to rotate · scroll to zoom · hover the numbered stations and blue dots)",
                   font=dict(size=14, color="#e2e8f0"), x=0.01),
        uirevision="keep", showlegend=False,
        hoverlabel=dict(bgcolor="#0f172a", bordercolor="#38bdf8", font=dict(size=13, color="#f8fafc"), align="left"),
        scene=dict(domain=dict(x=[0.0, 0.94], y=[0.26, 1.0]), bgcolor=bg,
                   xaxis=dict(range=[-z_max, -z_min], **axis), yaxis=dict(range=[-half, half], **axis),
                   zaxis=dict(range=[-half, half], **axis), aspectmode="manual",
                   aspectratio=dict(x=1.0, y=w / L, z=w / L),
                   camera=dict(eye=dict(x=-0.02, y=-0.68 if full else -0.46, z=0.32 if full else 0.24),
                               center=dict(x=-0.02, y=0.0, z=0.02),
                               up=dict(x=0, y=0, z=1), projection=dict(type="perspective"))),
        updatemenus=[dict(type="buttons", direction="left", showactive=False, x=0.0, y=0.0, xanchor="left",
                          yanchor="top", pad=dict(l=14, t=78, r=6), font=dict(size=15, color="#f1f5f9"),
                          bgcolor="#1e293b", bordercolor="#38bdf8", borderwidth=1.5, buttons=[
                              dict(label="  ▶   Play from start  ", method="animate",
                                   args=[None, dict(play, fromcurrent=False)]),
                              dict(label="  ⏵   Resume  ", method="animate",
                                   args=[None, dict(play, fromcurrent=True)]),
                              dict(label="  ⏸   Pause  ", method="animate",
                                   args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate",
                                                      transition=dict(duration=0))])])],
        sliders=[dict(active=idx.index(k_show), x=0.02, len=0.96, y=0.0, yanchor="top", pad=dict(t=26, b=0),
                      currentvalue=dict(visible=True, prefix="", xanchor="left", offset=10,
                                        font=dict(size=16, color="#f1f5f9")),
                      ticklen=0, minorticklen=0, font=dict(size=1, color="rgba(0,0,0,0)"), bgcolor="#334155",
                      bordercolor="#475569", borderwidth=1, activebgcolor="#38bdf8",
                      steps=[dict(label=readout(k), method="animate",
                                  args=[[str(k)], dict(mode="immediate", frame=dict(duration=0, redraw=True),
                                                       transition=dict(duration=0))]) for k in idx])])
    fig.layout.meta = {"live": live_values}       # per-frame HTML labels for player_html
    return fig


def _gauge_specs(res, full):
    """Gauges under the engine: value(k) per frame, range, colour and an optional red limit line."""
    c = res.config
    F = max(float(res.thrust.max()), 1e-9)
    specs = [dict(title="Thrust (kN)", value=lambda k: float(res.thrust[k]) / 1e3, max=1.15 * F / 1e3, fmt=".2f",
                  color="#f97316"),
             dict(title="Chamber pressure (bar)", value=lambda k: float(res.p_c[k]) / 1e5,
                  max=1.15 * float(res.p_c.max()) / 1e5, fmt=".1f", color="#3b82f6"),
             dict(title="Isp (s)", value=lambda k: float(res.isp[k]), max=1.15 * max(float(res.isp.max()), 1.0),
                  fmt=".0f", color="#22c55e")]
    if full:
        lim = c.jacket.T_wall_limit
        specs += [dict(title="Hottest wall (K)", value=lambda k: float(res.T_wg_max[k]),
                       max=max(1.3 * lim, 1.05 * float(res.T_wg_max.max())), fmt=".0f", color="#a855f7", limit=lim),
                  dict(title="Mixture ratio O/F", value=lambda k: float(np.nan_to_num(res.of_in[k])),
                       max=1.25 * c.propellant.of_max, fmt=".2f", color="#14b8a6")]
    else:
        specs += [dict(title="Chamber temperature (K)", value=lambda k: float(res.T_c[k]),
                       max=1.15 * float(res.T_c.max()), fmt=".0f", color="#ef4444"),
                  dict(title="Mass flow (kg/s)", value=lambda k: float(res.mdot_out[k]),
                       max=1.15 * max(float(res.mdot_out.max()), 1e-6), fmt=".3f", color="#14b8a6")]
    return specs


def _neg(a):
    """Negate coordinates, keeping None gaps (used to break polylines)."""
    if a is None:
        return None
    a = list(a) if not isinstance(a, np.ndarray) else a
    if isinstance(a, list) and any(v is None for v in a):
        return [None if v is None else -float(v) for v in a]
    return -np.asarray(a, dtype=np.float32)


def _turn(tr):
    """
    Lay the engine on its side. The scene is built with the engine axis along -z (flow downward);
    this rotation maps (x, y, z) -> (-z, -x, y): flow runs left -> right along +x, the cut-away wedge
    faces a camera on the -y side, and the old +y (fuel side) points up. A proper rotation (det = +1),
    so surface normals and lighting are unchanged.
    """
    if not hasattr(tr, "z") or tr.z is None:
        return tr
    x0, y0, z0 = tr.x, tr.y, tr.z
    tr.x, tr.y, tr.z = _neg(z0), _neg(x0), (y0 if isinstance(y0, np.ndarray) else list(y0))
    return tr


# ==========================================================================================
# Player: the figure plus playback controls that live OUTSIDE the plot
# ==========================================================================================
PLOTLY_CDN = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@{v}/plotly.min.js"


# light theme: the scene is built with dark UI colours; these swap them (text, panels, hover box) for light ones
LIGHT_FONT = {"#e2e8f0": "#1e293b", "#f8fafc": "#0f172a", "#f1f5f9": "#0f172a", "#cbd5e1": "#334155"}
LIGHT_BG = {"#0b1220": "#f4f7fb", "#1e293b": "#e2e8f0", "#0f172a": "#ffffff", "#334155": "#cbd5e1"}
PLAYER_COLORS = {
    False: dict(bg="#0b1220", ink="#e2e8f0", btn="#1e293b", btn_ink="#f1f5f9", btn_hover="#273449", edge="#38bdf8",
                muted="#94a3b8", live="#f8fafc", halo="#0b1220", shade="none"),
    True: dict(bg="#f4f7fb", ink="#1e293b", btn="linear-gradient(#ffffff, #eef2f7)", btn_ink="#0f172a",
               btn_hover="#e0f2fe", edge="#0284c7", muted="#475569", live="#0f172a", halo="#ffffff",
               shade="0 1px 2px rgba(15,23,42,.12)"),
}


def _light_colors(o, parent=""):
    """Swap the dark UI colours of a figure dict for light ones: font colours and *bgcolor values only."""
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, str):
                if k == "color" and parent.endswith("font"):
                    o[k] = LIGHT_FONT.get(v.lower(), v)
                elif k.endswith("bgcolor"):
                    o[k] = LIGHT_BG.get(v.lower(), v)
            else:
                _light_colors(v, k)
    elif isinstance(o, (list, tuple)):
        for v in o:
            _light_colors(v, parent)
    return o


def player_html(fig, light=False):
    """
    The animated scene as a self-contained HTML page with its own Play / Resume / Pause buttons, time slider and
    readout. 3-D animation redraws the whole figure every frame; Plotly's in-figure buttons are redrawn too, which
    makes them flicker and lose clicks. These controls are ordinary page elements that the animation never touches,
    and frames are stepped one at a time (the next starts only after the previous has drawn), so Pause always lands.
    """
    import json
    import plotly.io as pio
    import plotly.offline as po

    f = go.Figure(fig)
    pc = PLAYER_COLORS[bool(light)]
    steps = f.layout.sliders[0].steps if f.layout.sliders else []
    names = [s.args[0][0] for s in steps]
    labels = [s.label for s in steps]
    start = f.layout.sliders[0].active if f.layout.sliders else 0
    meta = f.layout.meta if isinstance(f.layout.meta, dict) else {}
    live = [meta.get("live", {}).get(n, ["", ""]) for n in names]
    live_idx = next((i for i, t in enumerate(f.data) if t.name == "live"), -1)
    # anchor points (plain numbers: in the page the trace arrays are base64-encoded and not directly indexable)
    anchors = ([[float(f.data[live_idx].x[n]), float(f.data[live_idx].y[n]), float(f.data[live_idx].z[n])]
                for n in range(2)] if live_idx >= 0 else [])
    f.layout.meta = None
    f.layout.updatemenus = None          # remove the in-figure controls (an empty list would be ignored)
    f.layout.sliders = None
    f.update_layout(margin=dict(l=0, r=0, t=40, b=10))
    plot_h = int((f.layout.height or 900) - 130)
    f.update_layout(height=plot_h)
    # auto_play=False: to_html would otherwise start Plotly's own animation loop on load, racing this player
    # (out of sync labels, an animation Pause cannot stop, extra load on the main thread)
    # light theme: recolour the serialised figure last (it encodes the arrays, which the code above indexes)
    body = pio.to_html(_light_colors(f.to_plotly_json()) if light else f, full_html=False, include_plotlyjs=False,
                       div_id="scene", auto_play=False, validate=False,
                       config={"displaylogo": False, "responsive": True})
    cdn = PLOTLY_CDN.format(v=po.get_plotlyjs_version())
    return f"""<!doctype html><html><head><meta charset="utf-8">
<script src="{cdn}"></script>
<style>
  html, body {{ margin: 0; background: {pc["bg"]}; color: {pc["ink"]};
               font-family: {FONT}; }}
  #bar {{ padding: 6px 14px 12px; }}
  #readout {{ font-size: 16px; min-height: 24px; margin: 2px 0 8px; letter-spacing: .01em; }}
  #slider {{ width: 100%; accent-color: {pc["edge"]}; height: 18px; margin: 0 0 10px; cursor: pointer; }}
  .btn {{ font: 600 15px {FONT}; color: {pc["btn_ink"]}; background: {pc["btn"]}; border: 1.5px solid {pc["edge"]};
          border-radius: 10px; padding: 8px 18px; margin-right: 8px; cursor: pointer; user-select: none;
          box-shadow: {pc["shade"]}; }}
  .btn:hover {{ background: {pc["btn_hover"]}; }}
  .btn.primary {{ background: #0284c7; border-color: #0284c7; color: #ffffff; }}
  .btn.primary:hover {{ background: #0369a1; }}
  .btn.on {{ box-shadow: 0 0 0 2px {pc["edge"]} inset; }}
  #state {{ font-size: 14px; color: {pc["muted"]}; margin-left: 6px; }}
  #offline {{ display: none; padding: 40px; font-size: 16px; }}
  .live {{ position: absolute; pointer-events: none; font: 18px {FONT}; color: {pc["live"]}; line-height: 1.25;
           text-shadow: 0 1px 3px {pc["halo"]}, 0 0 6px {pc["halo"]}; white-space: nowrap; }}
  .live b {{ font-weight: 700; }}
</style></head><body>
{body}
<div id="offline">The 3-D view needs an internet connection the first time (it loads Plotly from a CDN).</div>
<div id="bar">
  <div id="readout"></div>
  <input id="slider" type="range" min="0" max="{max(len(names) - 1, 0)}" value="{start}" step="1">
  <button class="btn primary" id="play">&#9654;&nbsp; Play from start</button>
  <button class="btn" id="resume">&#9205;&nbsp; Resume</button>
  <button class="btn" id="pause">&#10074;&#10074;&nbsp; Pause</button>
  <span id="state">paused</span>
</div>
<script>
(function () {{
  const NAMES = {json.dumps(names)}, LABELS = {json.dumps(labels)}, FRAME_MS = {FRAME_MS};
  const LIVE = {json.dumps(live)}, ANCHORS = {json.dumps(anchors)};
  const gd = document.getElementById("scene"), slider = document.getElementById("slider");
  const readout = document.getElementById("readout"), state = document.getElementById("state");
  let i = {int(start)}, playing = false, timer = null, run = 0;   // run: id of the current play loop
  if (typeof Plotly === "undefined") {{ document.getElementById("offline").style.display = "block"; return; }}
  // ---- live values: HTML labels projected onto 3-D anchor points (cheap; 3-D text is re-triangulated on change)
  const labels = [0, 1].map(() => {{ const d = document.createElement("div"); d.className = "live";
                                     document.body.appendChild(d); return d; }});
  function sceneObj() {{ return gd._fullLayout && gd._fullLayout.scene && gd._fullLayout.scene._scene; }}
  function project(p, M) {{                         // column-major 4x4 matrix times point
    return [0, 1, 2, 3].map(r => M[r] * p[0] + M[4 + r] * p[1] + M[8 + r] * p[2] + M[12 + r] * p[3]);
  }}
  function placeLabels() {{
    const sc = sceneObj();
    if (!sc || !sc.glplot || ANCHORS.length < 2) return;
    const cp = sc.glplot.cameraParams, ds = sc.dataScale || [1, 1, 1];
    const r = sc.glplot.canvas.getBoundingClientRect();
    const texts = LIVE[i] || ["", ""];
    for (let n = 0; n < 2; n++) {{
      let p = [ANCHORS[n][0] * ds[0], ANCHORS[n][1] * ds[1], ANCHORS[n][2] * ds[2], 1];
      p = project(project(project(p, cp.model), cp.view), cp.projection);
      const el = labels[n];
      if (p[3] <= 0) {{ el.style.display = "none"; continue; }}
      el.style.display = "block"; el.innerHTML = texts[n];
      const sx = r.left + window.scrollX + (p[0] / p[3] + 1) / 2 * r.width;
      const sy = r.top + window.scrollY + (1 - p[1] / p[3]) / 2 * r.height;
      el.style.left = sx + "px"; el.style.top = (sy + 4) + "px";
      el.style.transform = n === 0 ? "translateX(-50%)" : "none";   // chamber centred; exit label to the right
    }}
  }}
  // ---- keep the user's rotation: copy the live camera into the figure before each frame is drawn
  function keepCamera() {{
    const sc = sceneObj();
    if (sc && sc.getCamera) gd.layout.scene.camera = sc.getCamera();
  }}
  function show(j) {{
    i = Math.max(0, Math.min(NAMES.length - 1, j));
    slider.value = i; readout.innerHTML = LABELS[i] || "";
    keepCamera();
    return Plotly.animate(gd, [NAMES[i]], {{mode: "immediate", frame: {{duration: 0, redraw: true}},
                                           transition: {{duration: 0}}}}).then(placeLabels);
  }}
  function setState() {{
    state.textContent = playing ? "playing" : "paused";
    document.getElementById("pause").classList.toggle("on", !playing);
  }}
  // every Pause / Play starts a new run id; a frame that finishes drawing after the run changed (a quick
  // Pause -> Resume) must not schedule another step, or two loops would advance the animation at once
  function stop() {{ playing = false; run++; clearTimeout(timer); setState(); }}
  function step(r) {{
    if (!playing || r !== run) return;
    if (i >= NAMES.length - 1) {{ stop(); return; }}
    show(i + 1).then(() => {{ if (playing && r === run) timer = setTimeout(() => step(r), FRAME_MS); }});
  }}
  function play(fromStart) {{
    stop(); playing = true; setState();
    const r = run, restart = fromStart || i >= NAMES.length - 1;   // Resume at the last frame starts over
    (restart ? show(0) : Promise.resolve()).then(() => {{
      if (playing && r === run) timer = setTimeout(() => step(r), FRAME_MS);
    }});
  }}
  document.getElementById("play").onclick = () => play(true);
  document.getElementById("resume").onclick = () => play(false);
  document.getElementById("pause").onclick = stop;
  slider.oninput = (e) => {{ stop(); show(+e.target.value); }};
  window.playerIndex = () => i;                     // used by the automated UI tests
  window.playerCamera = () => {{ const sc = sceneObj(); return sc && sc.getCamera ? sc.getCamera() : null; }};
  readout.innerHTML = LABELS[i] || ""; setState();
  gd.on && gd.on("plotly_relayouting", placeLabels); // follow the labels while the user rotates or zooms
  gd.on && gd.on("plotly_relayout", placeLabels);
  window.addEventListener("resize", placeLabels);
  (function waitForScene(n) {{                       // first placement once the WebGL scene exists
    if (sceneObj() && sceneObj().glplot) placeLabels(); else if (n < 100) setTimeout(() => waitForScene(n + 1), 100);
  }})(0);
}})();
</script></body></html>"""
