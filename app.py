"""
AME 310 Virtual Thermodynamics Lab -- Rocket Engine & Nozzle Simulator
Run with:   streamlit run app.py

UI layer only. All thermodynamics lives in core/; missions in game/; drawings in viz/.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from core.gas import GASES
from core.nozzle import NozzleGeometry, nozzle_profile
from core.transient import EngineConfig, simulate, steady_chamber_pressure
from core.combustion import PROPELLANTS
from core.cooling import CoolingJacket, WALL_MATERIALS
from core.engine import FullEngineConfig, simulate_engine, steady_operating_point
from core import validation, performance
from game.missions import MISSIONS
from viz import plots, diagram, scene3d

st.set_page_config(page_title="Rocket Engine Virtual Lab", layout="wide")

AMBIENT_PRESETS = {"Sea level (1.013 bar)": 101325.0, "5 km (0.540 bar)": 54020.0,
                   "10 km (0.265 bar)": 26500.0, "20 km (0.055 bar)": 5529.0, "Vacuum": 0.0}

ss = st.session_state
ss.setdefault("saved_runs", [])   # list of (label, result)
ss.setdefault("last_basic", None)
ss.setdefault("last_full", None)
ss.setdefault("last_mission", None)

# st.fragment (Streamlit >= 1.37) lets the "inspect an instant" slider rerun without rebuilding the 3-D scene
fragment = getattr(st, "fragment", lambda f: f)


# =====================================================================
# Controls: basic lab
# =====================================================================
def basic_controls(prefix: str, locked: dict | None = None) -> EngineConfig:
    """Parameter panel for the basic chamber + nozzle lab. Locked keys are shown but disabled."""
    locked = locked or {}
    L = lambda k: k in locked
    c = st.sidebar

    c.subheader("Propellant / working gas")
    gas_names = list(GASES)
    gname = c.selectbox("Gas model", gas_names, key=prefix + "gas",
                        index=gas_names.index(locked.get("gas", gas_names[3])), disabled=L("gas"))
    gas = GASES[gname]
    feed_mode = c.radio("Feed system", ["pump", "blowdown"], key=prefix + "feed", horizontal=True,
                        index=["pump", "blowdown"].index(locked.get("feed_mode", "pump")), disabled=L("feed_mode"),
                        format_func=lambda m: "Pump-fed (hot fire)" if m == "pump" else "Blowdown tank (cold gas)")

    cfg = dict(gas=gas, feed_mode=feed_mode)
    if feed_mode == "pump":
        cfg["mdot_feed"] = c.slider("Propellant mass flow ṁ [kg/s]", 0.1, 50.0, 5.0, 0.1, key=prefix + "mdot")
        cfg["T_feed"] = c.slider("Inflow / flame temperature [K]", 250.0, 4000.0,
                                 float(locked.get("T_feed", gas.T_typical)), 10.0, key=prefix + "Tf",
                                 disabled=L("T_feed"))
    else:
        cfg["tank_p_init"] = c.slider("Tank initial pressure [bar]", 10.0, 400.0, 200.0, 5.0, key=prefix + "pt") * 1e5
        cfg["tank_volume"] = c.slider("Tank volume [L]", 1.0, 200.0, 50.0, 1.0, key=prefix + "Vt") / 1000
        cfg["tank_T_init"] = c.slider("Tank temperature [K]", 200.0, 600.0,
                                      float(locked.get("tank_T_init", 300.0)), 5.0, key=prefix + "Tt",
                                      disabled=L("tank_T_init"))
        cfg["valve_area"] = c.slider("Valve flow area [mm²]", 1.0, 500.0, 30.0, 1.0, key=prefix + "Av") * 1e-6
        cfg["T_feed"] = cfg["tank_T_init"]
    cfg["throttle"] = c.slider("Throttle / valve opening [-]", 0.0, 1.0, 1.0, 0.05, key=prefix + "thr")

    c.subheader("Combustion chamber")
    cfg["chamber_volume"] = c.slider("Chamber volume [L]", 0.05, 50.0, 10.0, 0.05, key=prefix + "Vc") / 1000
    cfg["hA_wall"] = c.slider("Wall heat-loss conductance hA [W/K]", 0.0, 2000.0, 0.0, 10.0, key=prefix + "hA")

    c.subheader("Nozzle")
    dt = c.slider("Throat diameter [mm]", 2.0, 200.0, 60.0 if feed_mode == "pump" else 8.0, 0.5, key=prefix + "dt")
    eps = c.slider("Expansion ratio Ae/At [-]", 1.0, 200.0, 8.0 if feed_mode == "pump" else 20.0, 0.5, key=prefix + "eps")
    geom = NozzleGeometry(dt / 1000, eps)
    c.caption(f"Exit diameter = {geom.exit_diameter*1000:.1f} mm")

    pa, t_open, t_close, t_end = environment_controls(c, prefix, locked, 2.0)
    return EngineConfig(nozzle=geom, ambient_pressure=pa, valve_open_time=t_open,
                        valve_close_time=t_close, t_end=t_end, **cfg)


def environment_controls(c, prefix, locked, default_burn):
    c.subheader("Environment & timing")
    if "ambient_pressure" in locked:
        pa = locked["ambient_pressure"]
        c.text_input("Ambient pressure", f"{pa/1e5:.3f} bar (locked)", disabled=True, key=prefix + "pa_l")
    else:
        pa = AMBIENT_PRESETS[c.selectbox("Ambient", list(AMBIENT_PRESETS), key=prefix + "pa")]
    if "valve_close_time" in locked:
        t_open, t_close, t_end = locked["valve_open_time"], locked["valve_close_time"], locked["t_end"]
        c.caption(f"Burn schedule locked: valves open {t_open}–{t_close} s, simulated to {t_end} s")
    else:
        burn = c.slider("Burn duration [s]", 0.2, 20.0, default_burn, 0.1, key=prefix + "tb")
        t_open, t_close, t_end = 0.05, 0.05 + burn, 0.05 + burn * 1.25 + 0.2
    return pa, t_open, t_close, t_end


# =====================================================================
# Controls: full engine lab
# =====================================================================
def full_controls(prefix: str, locked: dict | None = None) -> FullEngineConfig:
    locked = locked or {}
    L = lambda k: k in locked
    c = st.sidebar

    c.subheader("Propellants")
    names = list(PROPELLANTS)
    pname = c.selectbox("Propellant combination", names, key=prefix + "prop",
                        index=names.index(locked.get("propellant", "LOX / Methane")), disabled=L("propellant"))
    prop = PROPELLANTS[pname]

    c.subheader("Pumps")
    p_f = c.slider("Fuel pump discharge pressure [bar]", 10.0, 250.0, float(locked.get("p_fuel_supply", 70e5)) / 1e5,
                   1.0, key=prefix + "pf", disabled=L("p_fuel_supply")) * 1e5
    p_o = c.slider("LOX pump discharge pressure [bar]", 10.0, 250.0, float(locked.get("p_ox_supply", 60e5)) / 1e5,
                   1.0, key=prefix + "po", disabled=L("p_ox_supply")) * 1e5
    eta_p = c.slider("Pump efficiency [-]", 0.3, 0.9, 0.65, 0.05, key=prefix + "etap")

    c.subheader("Mixing valves")
    fv = c.slider("Fuel mixing valve opening [%]", 0, 100, 100, 1, key=prefix + "fv") / 100
    ov = c.slider("LOX mixing valve opening [%]", 0, 100, 100, 1, key=prefix + "ov") / 100
    live = c.empty()   # filled in below with the predicted operating point

    c.subheader("Combustion chamber")
    dt = c.slider("Throat diameter [mm]", 20.0, 150.0, 62.0, 1.0, key=prefix + "dt")
    lstar = c.slider("Characteristic length L* = V/At [m]", 0.4, 3.0, 1.1, 0.05, key=prefix + "ls",
                     help="Chamber volume divided by throat area. Longer = more residence time, slower transients, "
                          "more wall area to cool.")
    cr = c.slider("Contraction ratio Ac/At [-]", 2.0, 8.0, 4.0, 0.5, key=prefix + "cr")

    c.subheader("Nozzle")
    eps = c.slider("Expansion ratio Ae/At [-]", 1.5, 100.0, 6.0, 0.5, key=prefix + "eps")
    geom = NozzleGeometry(dt / 1000, eps, contraction_ratio=cr)

    c.subheader("Cooling jacket")
    modes = ["regen", "none"]
    cooling = c.radio("Cooling", modes, key=prefix + "cool", index=modes.index(locked.get("cooling", "regen")),
                      disabled=L("cooling"),
                      format_func=lambda m: "Regenerative (fuel in wall channels)" if m == "regen" else "None (bare wall)")
    mats = list(WALL_MATERIALS)
    mat = c.selectbox("Wall material", mats, key=prefix + "mat", index=mats.index(locked.get("material", mats[0])),
                      disabled=L("material"))
    c.caption(f"k = {WALL_MATERIALS[mat][0]:.0f} W/m·K, limit {WALL_MATERIALS[mat][1]:.0f} K")
    tw = c.slider("Wall thickness [mm]", 0.3, 5.0, 1.0, 0.1, key=prefix + "tw", disabled=cooling == "none")
    nch = c.slider("Number of channels", 20, 300, 100, 5, key=prefix + "nch", disabled=cooling == "none")
    wch = c.slider("Channel width [mm]", 0.5, 4.0, 1.2, 0.1, key=prefix + "wch", disabled=cooling == "none")
    hch = c.slider("Channel height [mm]", 0.5, 8.0, 2.5, 0.1, key=prefix + "hch", disabled=cooling == "none")
    jacket = CoolingJacket(nch, wch / 1000, hch / 1000, tw / 1000, mat)

    c.subheader("Tanks")
    mft = c.slider("Fuel loaded [kg]", 1.0, 200.0, 20.0, 1.0, key=prefix + "mft")
    mot = c.slider("LOX loaded [kg]", 1.0, 400.0, 50.0, 1.0, key=prefix + "mot")

    with c.expander("Injector & valve sizes (advanced)"):
        inj_f = st.slider("Injector fuel orifices Cd·A [mm²]", 5.0, 400.0, 55.0, 1.0, key=prefix + "injf") * 1e-6
        inj_o = st.slider("Injector LOX orifices Cd·A [mm²]", 5.0, 400.0, 90.0, 1.0, key=prefix + "injo") * 1e-6
        vf = st.slider("Fuel valve Cd·A fully open [mm²]", 5.0, 400.0, 60.0, 1.0, key=prefix + "vf") * 1e-6
        vo = st.slider("LOX valve Cd·A fully open [mm²]", 5.0, 400.0, 120.0, 1.0, key=prefix + "vo") * 1e-6
        ramp = st.slider("Valve stroke time [ms]", 5, 300, 50, 5, key=prefix + "ramp") / 1000

    pa, t_open, t_close, t_end = environment_controls(c, prefix, locked, 2.0)
    ramp = min(ramp, 0.45 * (t_close - t_open))

    cfg = FullEngineConfig(propellant=prop, nozzle=geom, chamber_volume=lstar * geom.At, ambient_pressure=pa,
                           p_fuel_supply=p_f, p_ox_supply=p_o, pump_efficiency=eta_p, fuel_valve=fv, ox_valve=ov,
                           valve_cda_fuel=vf, valve_cda_ox=vo, inj_cda_fuel=inj_f, inj_cda_ox=inj_o,
                           cooling=cooling, jacket=jacket, m_fuel_tank0=mft, m_ox_tank0=mot,
                           valve_open_time=t_open, valve_close_time=t_close, valve_ramp=ramp, t_end=t_end)

    # live prediction of where the engine will settle (algebraic flow balance, no ODE)
    op = steady_operating_point(cfg)
    if op is None:
        live.warning("With these settings the engine cannot run (no flow).")
    else:
        live.info(f"Predicted steady point:  O/F = {op['of']:.2f} · p_c = {op['p_c']/1e5:.1f} bar · "
                  f"ṁ = {op['mdot_f'] + op['mdot_ox']:.2f} kg/s")
    return cfg


# =====================================================================
# Result displays
# =====================================================================
def scene(res, key):
    """3-D animated view. Cached per result so widget interaction does not rebuild it."""
    cache = ss.setdefault("_scene_cache", {})
    if cache.get(key, (None, None))[0] is not res:
        cache[key] = (res, scene3d.build_scene(res))
    st.plotly_chart(cache[key][1], key=key + "_scene3d")
    st.caption("Drag to rotate · scroll to zoom. ▶ Play from start runs the whole burn (start-up and shutdown in slow motion); "
               "drag the slider to scrub. Moving dots show where propellant and gas are flowing. Chamber and nozzle are to scale; "
               "tanks, pumps, valves and pipes are symbolic.")


def validation_table(checks):
    st.dataframe(pd.DataFrame([{"Check": c["check"], "Relative error": f"{c['rel_error']:.2e}",
                                "Pass": "✅" if c["passed"] else "❌"} for c in checks]), hide_index=True)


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
    st.plotly_chart(plots.steady_vs_transient(res, sp), key=key + "_svt")
    fmt = lambda v: "—" if v is None else f"{v:.3g}" if abs(v) < 1 else f"{v:,.2f}"
    st.dataframe(pd.DataFrame([{k: (fmt(v) if not isinstance(v, str) else v) for k, v in r.items()} for r in rows]),
                 hide_index=True)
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
    a.plotly_chart(plots.basic_energy_bars(eb), key=key + "_eb")
    b.markdown("**Chamber first law** (transient control volume)")
    b.latex(r"\Delta U_{c} = \int \dot m_{in} h_{in}\,dt - \int \dot m_{out} h_c\,dt + \int \dot Q\,dt")
    eff = 100 * eb["Jet kinetic energy (work output)"] / eb["Enthalpy into nozzle"] if eb["Enthalpy into nozzle"] > 0 else 0
    b.markdown(f"- Nozzle conversion efficiency (jet KE ÷ enthalpy in): **{eff:.1f}%**\n"
               f"- Balance residual: {eb['residual']:.2e} kJ (relative {eb['relative residual']:.1e})")
    b.caption("The nozzle is adiabatic, so the enthalpy it receives leaves either as jet kinetic energy (useful work) "
              "or as enthalpy still in the hot exhaust.")


def show_basic(res, key="basic"):
    cfg = res.config
    k_peak = int(np.argmax(res.thrust))
    m = st.columns(5)
    m[0].metric("Peak thrust", f"{res.thrust.max()/1e3:.2f} kN")
    m[1].metric("Isp at peak", f"{res.isp[k_peak]:.1f} s")
    m[2].metric("Max p_c", f"{res.p_c.max()/1e5:.1f} bar")
    m[3].metric("Total impulse", f"{res.total_impulse:.0f} N·s")
    m[4].metric("Propellant used", f"{res.M_out[-1]:.2f} kg")
    for w in res.warnings:
        st.warning(w)

    st.markdown("#### 3-D engine view")
    scene(res, key)

    @fragment
    def inspect():
        st.markdown("#### Inspect an instant")
        k = st.slider("Time", 0, res.t.size - 1, k_peak, key=key + "_k", format="step %d")
        st.caption(f"t = {res.t[k]:.3f} s · {res.regime[k]}")
        st.plotly_chart(diagram.basic_schematic(res, k), key=key + "_sch")
        prof = nozzle_profile(res.p_c[k], res.T_c[k], cfg.ambient_pressure, cfg.gas, cfg.nozzle, n=150)
        st.plotly_chart(plots.nozzle_distributions(prof), key=key + "_dist")
    inspect()

    st.markdown("#### Time histories")
    st.plotly_chart(plots.time_history([res], ["this run"]), key=key + "_th")
    if cfg.feed_mode == "blowdown":
        st.plotly_chart(plots.tank_history(res), key=key + "_tank")
    basic_energy_section(res, key)
    steady_section(res, key)
    with st.expander("Validation: conservation & consistency checks"):
        validation_table(validation.run_all(res))


def show_full(res, key="full"):
    cfg = res.config
    k0 = res.steady_index()
    s = res.summary()
    m = st.columns(6)
    m[0].metric("Thrust", f"{s['Thrust [kN]']:.2f} kN")
    m[1].metric("Isp", f"{s['Isp [s]']:.1f} s")
    m[2].metric("Chamber", f"{s['p_c [bar]']:.1f} bar", f"{s['T_c [K]']:.0f} K", delta_color="off")
    m[3].metric("Mixture ratio O/F", f"{s['O/F']:.2f}")
    m[4].metric("Hottest wall", f"{s['Max wall T [K]']:.0f} K",
                f"limit {cfg.jacket.T_wall_limit:.0f} K", delta_color="off")
    m[5].metric("Fuel at injector", f"{s['Fuel at injector [K]']:.0f} K",
                f"+{s['Fuel at injector [K]'] - cfg.propellant.fuel.T_tank:.0f} K from cooling", delta_color="off")
    for w in res.warnings:
        st.warning(w)

    st.markdown("#### 3-D engine view")
    scene(res, key)

    @fragment
    def inspect():
        st.markdown("#### Inspect an instant")
        k = st.slider("Time", 0, res.t.size - 1, k0, key=key + "_k", format="step %d")
        st.caption(f"t = {res.t[k]:.3f} s · {res.regime[k]}")
        st.plotly_chart(diagram.full_schematic(res, k), key=key + "_sch")
        a, b = st.columns([3, 2])
        a.markdown("**Through the wall** — hot gas → wall → fuel")
        a.plotly_chart(plots.jacket_profiles(res.jackets[k], cfg.jacket, cfg.propellant.fuel, cfg.cooling == "regen"),
                       key=key + "_jac")
        b.markdown("**Where the power goes**")
        b.plotly_chart(plots.energy_bars(res, k), key=key + "_en")
        b.caption("The heat the wall takes from the gas returns to the chamber in the fuel, so regenerative "
                  "cooling costs pump power (pressure drop), not energy.")
        prof = nozzle_profile(res.p_c[k], res.T_c[k], cfg.ambient_pressure, res.gases[k], cfg.nozzle, n=150)
        st.plotly_chart(plots.nozzle_distributions(prof), key=key + "_dist")
    inspect()

    st.markdown("#### Time histories")
    st.plotly_chart(plots.engine_history(res), key=key + "_hist")
    steady_section(res, key)

    st.markdown("#### Mixture-ratio performance map")
    fig, _, _ = plots.of_sweep(cfg.propellant, res.p_c[k0], cfg.ambient_pressure, cfg.nozzle, res.of_in[k0])
    st.plotly_chart(fig, key=key + "_of")
    st.caption(f"Isp this engine would give at each O/F, at the same chamber pressure ({res.p_c[k0]/1e5:.1f} bar) and nozzle.")

    with st.expander("Component table (steady part of the burn)"):
        fuel, ox = cfg.propellant.fuel, cfg.propellant.ox
        rows = [
            ("Fuel pump", "SSSF", f"{res.mdot_f[k0]:.2f} kg/s, 3 → {cfg.p_fuel_supply/1e5:.0f} bar"),
            ("LOX pump", "SSSF", f"{res.mdot_ox[k0]:.2f} kg/s, 3 → {cfg.p_ox_supply/1e5:.0f} bar"),
            ("Both pumps", "SSSF", f"shaft power {res.pump_power[k0]/1e3:.1f} kW"),
            ("Cooling jacket", "SSSF heat exchanger",
             f"Q = {res.Q_regen[k0]/1e3:.0f} kW, fuel {fuel.T_tank:.0f} → {res.T_fuel_inj[k0]:.0f} K, "
             f"Δp = {res.dp_jacket[k0]/1e5:.1f} bar, v = {res.jackets[k0].velocity:.1f} m/s"),
            ("Injector", "SSSF", f"Δp fuel {res.dp_inj_fuel[k0]/1e5:.1f} bar, LOX {res.dp_inj_ox[k0]/1e5:.1f} bar"),
            ("Chamber", "Transient CV", f"{res.p_c[k0]/1e5:.1f} bar, {res.T_c[k0]:.0f} K, L* = {cfg.L_star:.2f} m"),
            ("Nozzle", "SSSF", f"{res.regime[k0]}, Me = {res.Me[k0]:.2f}, pe = {res.pe[k0]/1e5:.3f} bar"),
            ("Tanks", "Transient CV", f"fuel {res.m_ft[-1]:.1f} kg left, LOX {res.m_ot[-1]:.1f} kg left"),
        ]
        st.dataframe(pd.DataFrame(rows, columns=["Component", "Type", "Operating condition"]), hide_index=True)
    with st.expander("Validation: conservation & consistency checks"):
        validation_table(validation.engine_checks(res))


def save_button(col, res, key):
    label = col.text_input("Label", f"Run {len(ss.saved_runs)+1}", label_visibility="collapsed", key=key + "_lbl")
    if col.button("💾 Save for comparison", key=key + "_save"):
        ss.saved_runs.append((label, res))
        st.toast(f"Saved '{label}'")


# =====================================================================
# Pages
# =====================================================================
def page_menu():
    st.title("🚀 Rocket Engine Virtual Thermodynamics Lab")
    st.markdown("""
An integrated **steady-flow + transient** system (AME 310, Part F). Pick a module in the sidebar:

| Module | What it is |
|---|---|
| **Free Play · Basic Lab** | Chamber + converging–diverging nozzle. Learn choking, shocks, over/under-expansion. |
| **Free Play · Full Engine Lab** | Tanks → pumps → mixing valves → regenerative cooling jacket → injector → chamber → nozzle. |
| **Mission Mode** | Engineering challenges, scored on efficiency and hardware limits. |
| **Comparison Mode** | Save runs from either lab and overlay them. |
| **Assumptions** | The modeling assumptions behind every component. |

**Free Play** means every parameter is yours to change, with no objectives or score: explore, then save runs
to Comparison Mode. **Mission Mode** locks part of the design and scores what you do with the rest.

**Transient control volumes** (mass and energy stored, changing in time): propellant tanks, combustion chamber.
**Steady-flow devices** (solved quasi-steadily each instant): pumps, valves, cooling-jacket heat exchanger,
injector, nozzle.
""")


def page_basic():
    st.header("Free Play · Basic Lab — chamber + nozzle")
    st.caption("Free Play: every slider is unlocked and there is no score. Try a design, run it, save it for comparison.")
    cfg = basic_controls("fp_")
    b1, b2, b3 = st.columns(3)
    if b1.button("🔥 Run simulation", type="primary"):
        with st.spinner("Integrating chamber ODEs…"):
            ss.last_basic = simulate(cfg)
    if b2.button("Reset"):
        ss.last_basic = None
    if ss.last_basic is not None:
        save_button(b3, ss.last_basic, "fp")
        if cfg.feed_mode == "pump":
            st.caption(f"Analytical steady p_c for the current sliders: {steady_chamber_pressure(cfg)/1e5:.2f} bar")
        show_basic(ss.last_basic, "fp")
    else:
        st.info("Set the parameters in the sidebar, then press **Run simulation**.")


def page_full():
    st.header("Free Play · Full Engine Lab — every component")
    st.caption("Free Play: every slider is unlocked and there is no score. Try a design, ignite it, save it for comparison.")
    cfg = full_controls("fe_")
    b1, b2, b3 = st.columns(3)
    if b1.button("🔥 Ignite", type="primary"):
        with st.spinner("Simulating start-up, burn and shutdown…"):
            ss.last_full = simulate_engine(cfg)
    if b2.button("Reset"):
        ss.last_full = None
    if ss.last_full is not None:
        save_button(b3, ss.last_full, "fe")
        show_full(ss.last_full, "fe")
    else:
        st.info("Set pumps, mixing valves, chamber, nozzle and cooling jacket in the sidebar, then press **Ignite**. "
                "The blue box under the valves predicts where the engine will settle as you move the sliders.")


def page_missions():
    st.header("Mission Mode")
    best = ss.setdefault("best_scores", {})
    by_title = {m.title: k for k, m in MISSIONS.items()}
    key = by_title[st.selectbox("Mission", list(by_title))]
    mis = MISSIONS[key]
    full = mis.kind == "full"

    st.info(mis.briefing)
    c1, c2 = st.columns([3, 1])
    with c1.expander("Hints"):
        for h in mis.hints:
            st.write("• " + h)
    c2.metric("Your best score", f"{best[key]:.1f} / 100" if key in best else "—")

    cfg = (full_controls if full else basic_controls)("ms_" + key, locked=mis.locked)
    st.markdown("**How to play:** set the unlocked sliders in the sidebar (greyed-out ones are fixed by the "
                "mission), then press the button. Every objective below must show ✅.")
    if st.button("🚀 Attempt mission", type="primary", key="attempt_" + key):
        with st.spinner("Running the simulation…"):
            try:
                res = simulate_engine(cfg) if full else simulate(cfg)
                out = mis.evaluate(res)
            except Exception as e:                      # never leave the player with a stack trace
                st.error(f"The simulation could not run with these settings: {e}")
                return
        attempts = ss.setdefault("attempts", {})
        attempts[key] = attempts.get(key, 0) + 1
        ss.last_mission = (key, res, out, attempts[key])
        if out.passed:
            best[key] = max(best.get(key, 0.0), out.score)
            st.rerun()                                  # refresh the "best score" tile

    if not (ss.last_mission and ss.last_mission[0] == key):
        st.caption("No attempt yet for this mission.")
        return
    _, res, out, n_try = ss.last_mission
    n_ok = sum(o.ok for o in out.objectives)
    if out.passed:
        st.success(f"✅ MISSION COMPLETE (attempt {n_try}) — score {out.score:.1f} / 100")
    else:
        st.error(f"❌ MISSION NOT COMPLETE (attempt {n_try}) — {n_ok} of {len(out.objectives)} objectives met. "
                 "Adjust the sliders and attempt again.")
    st.dataframe(pd.DataFrame([{"": "✅" if o.ok else "❌", "Objective": o.name, "Required": o.target,
                                "Your engine": o.actual} for o in out.objectives]), hide_index=True)
    st.caption(("Score: " if out.passed else "Score if all objectives were met: ") + out.score_text)
    for tip in out.tips:
        st.write("💡 " + tip)
    st.divider()
    (show_full if full else show_basic)(res, "ms_" + key)


def page_scoreboard_sidebar():
    best = ss.get("best_scores", {})
    if best:
        st.sidebar.caption("Missions completed: " + ", ".join(f"{MISSIONS[k].title.split(' · ')[0]} ({v:.0f})"
                                                              for k, v in sorted(best.items(), key=lambda kv: MISSIONS[kv[0]].title)))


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
    st.plotly_chart(plots.comparison_history(runs, chosen), key="cmp_hist")

    st.markdown("#### Energy transfer over the whole run")
    st.plotly_chart(plots.energy_comparison(metrics, chosen), key="cmp_energy")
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
    st.dataframe(table)
    with st.expander("Run settings and design-point values"):
        settings = {}
        for lab, r in zip(chosen, runs):
            for name, v in r.summary().items():
                settings.setdefault(name, {})[lab] = fmt(v)
        st.dataframe(pd.DataFrame(settings).T.reindex(columns=chosen).fillna("—"))
    if st.button("Clear saved runs"):
        ss.saved_runs = []
        st.rerun()


def page_assumptions():
    st.header("Modeling assumptions")
    st.markdown("""
**Gas** — calorically perfect ideal gas. In the Full Engine Lab its γ, molar mass and flame temperature come from
a chemical-equilibrium table versus mixture ratio (Cantera, GRI-Mech 3.0 thermo, liquid reactants, 50 bar);
composition is frozen through the nozzle.

**Combustion** — instantaneous and complete to equilibrium on injection; no kinetics, droplets or ignition delay.
Outside the tabulated O/F range the excess propellant is treated as inert.

**Chamber & tanks (transient control volumes)** — uniform state, negligible velocity (static = stagnation),
kinetic/potential energy neglected. Liquid propellants are incompressible with constant properties.

**Pumps (SSSF)** — incompressible, W = ṁΔp/(ρη); discharge pressure is set directly. Tank pressure 3 bar.

**Mixing valves & injector (SSSF)** — orifices, Δp = ṁ²/(2ρ(C_dA)²); valve opening scales the area linearly.

**Cooling jacket (SSSF heat exchanger)** — 1-D radial resistances: Bartz gas-side coefficient, wall conduction,
Dittus–Boelter coolant side with rib fin effect; Darcy friction for pressure drop; constant coolant properties,
no boiling. Wall is quasi-steady (thin liner responds in ~10 ms). All wall heat is charged to the chamber and
returned by the fuel, so it cancels in the chamber energy balance. Bartz is known to over-predict throat flux.

**Nozzle (SSSF)** — 1-D, steady, adiabatic, isentropic except one normal shock; quasi-steady coupling to the
chamber (nozzle residence time ≪ chamber filling time); separation flagged, not modeled; no divergence loss.

**No reverse flow** through valves, injector or nozzle.

**Numerics** — ODEs with SciPy BDF (implicit, for stiff systems), integrated piecewise across valve events; nozzle regimes from closed-form
relations + Brent root finding; steady operating point from an algebraic flow balance.
""")


PAGES = {"Main Menu": page_menu, "Free Play · Basic Lab": page_basic, "Free Play · Full Engine Lab": page_full,
         "Mission Mode": page_missions, "Comparison Mode": page_compare, "Assumptions": page_assumptions}
page = st.sidebar.radio("Module", list(PAGES))
page_scoreboard_sidebar()
st.sidebar.divider()
PAGES[page]()
