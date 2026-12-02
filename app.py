"""
AME 310 Virtual Thermodynamics Lab -- Rocket Engine & Nozzle Simulator
Run with:   streamlit run app.py

UI layer only. All thermodynamics lives in core/; missions in game/; drawings in viz/.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import streamlit as st

from core.gas import GASES, RP1_PRODUCTS
from core.nozzle import NozzleGeometry, nozzle_profile
from core.transient import EngineConfig, simulate, steady_chamber_pressure
from core.combustion import PROPELLANTS
from core.cooling import CoolingJacket, WALL_MATERIALS
from core.engine import FullEngineConfig, simulate_engine, steady_operating_point
from core.turbopump import Turbopump, CYCLES, DRIVE_GASES
from core.atmosphere import pressure as atm_pressure
from core import validation, performance, export, sweep, investigations
from core.turbopump import delivered_power
from game.missions import MISSIONS
from viz import plots, diagram, scene3d

st.set_page_config(page_title="Rocket Engine Virtual Lab", layout="wide")

AMBIENT_PRESETS = {f"{lab} ({atm_pressure(h)/1e5:.3f} bar)": atm_pressure(h)
                   for lab, h in [("Sea level", 0.0), ("5 km", 5000.0), ("10 km", 10000.0), ("20 km", 20000.0)]}
AMBIENT_PRESETS["Vacuum"] = 0.0
CLIMB = "Climb during the burn (standard atmosphere)"

ss = st.session_state
ss.setdefault("saved_runs", [])   # list of (label, result)
ss.setdefault("last_basic", None)
ss.setdefault("last_full", None)
ss.setdefault("last_mission", None)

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
                        index=gas_names.index(locked.get("gas", RP1_PRODUCTS)), disabled=L("gas"))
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
    geom = divergence_controls(c, prefix, dt / 1000, eps)
    c.caption(f"Exit diameter = {geom.exit_diameter*1000:.1f} mm")

    pa, climb, t_open, t_close, t_end = environment_controls(c, prefix, locked, 2.0)
    return EngineConfig(nozzle=geom, ambient_pressure=pa, climb=climb, valve_open_time=t_open,
                        valve_close_time=t_close, t_end=t_end, **cfg)


def divergence_controls(c, prefix, throat_diameter, eps, **geom_kw):
    """Conical-nozzle half-angle and divergence loss; returns the NozzleGeometry."""
    half = c.slider("Diverging half-angle α [deg]", 8.0, 30.0, 15.0, 0.5, key=prefix + "half",
                    help="Cone half-angle of the diverging section. Smaller angles waste less momentum sideways "
                         "but make a longer, heavier nozzle.")
    loss = c.checkbox("Include divergence loss λ = (1 + cos α)/2", True, key=prefix + "divl",
                      help="Untick to see the ideal, perfectly axial exit flow.")
    geom = NozzleGeometry(throat_diameter, eps, half_angle_div_deg=half, divergence_loss=loss, **geom_kw)
    c.caption(f"λ = {geom.divergence_factor:.4f}: {100*(1-geom.divergence_factor):.2f}% of the jet momentum leaves "
              "sideways" if loss and eps > 1 else "λ = 1 (no divergence loss)")
    return geom


def environment_controls(c, prefix, locked, default_burn):
    c.subheader("Environment & timing")
    climb = None
    if "climb" in locked:
        climb = tuple(locked["climb"])
        pa = atm_pressure(climb[0])
        c.text_input("Ambient", f"climb {climb[0]/1000:.0f} → {climb[1]/1000:.0f} km (locked)", disabled=True,
                     key=prefix + "pa_l")
    elif "ambient_pressure" in locked:
        pa = locked["ambient_pressure"]
        c.text_input("Ambient pressure", f"{pa/1e5:.3f} bar (locked)", disabled=True, key=prefix + "pa_l")
    else:
        choice = c.selectbox("Ambient", list(AMBIENT_PRESETS) + [CLIMB], key=prefix + "pa")
        if choice == CLIMB:
            h0, h1 = c.slider("Altitude at ignition → at shutdown [km]", 0.0, 80.0, (0.0, 25.0), 0.5,
                              key=prefix + "alt_range")
            climb = (1000 * h0, 1000 * h1)
            pa = atm_pressure(climb[0])
            c.caption(f"Back pressure {atm_pressure(climb[0])/1e5:.3f} → {atm_pressure(climb[1])/1e5:.4f} bar. "
                      "Altitude rises linearly while the valves are open: a time-compressed ascent, "
                      "no vehicle dynamics.")
        else:
            pa = AMBIENT_PRESETS[choice]
    if "valve_close_time" in locked:
        t_open, t_close, t_end = locked["valve_open_time"], locked["valve_close_time"], locked["t_end"]
        c.caption(f"Burn schedule locked: valves open {t_open}–{t_close} s, simulated to {t_end} s")
    else:
        burn = c.slider("Burn duration [s]", 0.2, 20.0, default_burn, 0.1, key=prefix + "tb")
        t_open, t_close, t_end = 0.05, 0.05 + burn, 0.05 + burn * 1.25 + 0.2
    return pa, climb, t_open, t_close, t_end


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

    c.subheader("Turbopump (what drives the pumps)")
    cycles = list(CYCLES)
    cycle = c.selectbox("Power cycle", cycles, key=prefix + "cyc", format_func=CYCLES.get,
                        index=cycles.index(locked.get("cycle", "none")), disabled=L("cycle"),
                        help="None: the discharge pressures are simply imposed. Gas generator: burn a little extra "
                             "propellant fuel-rich to spin the turbine, then dump it. Expander: the fuel heated in the "
                             "cooling jacket spins the turbine on its way to the injector.")
    eta_t, pr, t_in, eta_m = 0.6, 20.0, 900.0, 0.95
    if cycle != "none":
        eta_t = c.slider("Turbine efficiency [-]", 0.3, 0.85, 0.6, 0.05, key=prefix + "etat")
        eta_m = c.slider("Mechanical efficiency (bearings, gears) [-]", 0.8, 1.0, 0.95, 0.01, key=prefix + "etam",
                         help="Share of the turbine's power that reaches the pumps: η_m·W_turbine = W_pumps.")
        if cycle == "gas_generator":
            pr = c.slider("Turbine pressure ratio [-]", 2.0, 40.0, 20.0, 0.5, key=prefix + "prgg")
            t_in = c.slider("Turbine inlet temperature [K]", 600.0, 1200.0, 900.0, 10.0, key=prefix + "tin",
                            help="Set by the gas-generator mixture ratio; limited by uncooled turbine blades.")
        else:
            pr = c.slider("Turbine pressure ratio [-]", 1.05, 3.0, 1.4, 0.05, key=prefix + "prex",
                          help="The turbine sits in the fuel line: the fuel pump must supply this ratio times the "
                               "injector inlet pressure.")
    tp = Turbopump(cycle, eta_t, pr, t_in, eta_m)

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
    geom = divergence_controls(c, prefix, dt / 1000, eps, contraction_ratio=cr)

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
    film = c.slider("Film cooling: share of fuel sprayed on the wall [%]", 0, 25, 0, 1, key=prefix + "film",
                    help="Film fuel shields the wall but does not burn, so it costs some Isp.") / 100

    c.subheader("Tanks")
    mft = c.slider("Fuel loaded [kg]", 1.0, 200.0, 20.0, 1.0, key=prefix + "mft")
    mot = c.slider("LOX loaded [kg]", 1.0, 400.0, 50.0, 1.0, key=prefix + "mot")

    with c.expander("Injector & valve sizes (advanced)"):
        inj_f = st.slider("Injector fuel orifices Cd·A [mm²]", 5.0, 400.0, 55.0, 1.0, key=prefix + "injf") * 1e-6
        inj_o = st.slider("Injector LOX orifices Cd·A [mm²]", 5.0, 400.0, 90.0, 1.0, key=prefix + "injo") * 1e-6
        vf = st.slider("Fuel valve Cd·A fully open [mm²]", 5.0, 400.0, 60.0, 1.0, key=prefix + "vf") * 1e-6
        vo = st.slider("LOX valve Cd·A fully open [mm²]", 5.0, 400.0, 120.0, 1.0, key=prefix + "vo") * 1e-6
        ramp = st.slider("Valve stroke time [ms]", 5, 300, 50, 5, key=prefix + "ramp") / 1000

    pa, climb, t_open, t_close, t_end = environment_controls(c, prefix, locked, 2.0)
    ramp = min(ramp, 0.45 * (t_close - t_open))

    c.subheader("Mid-burn valve event")
    t_thr, lvl = None, 1.0
    if c.checkbox("Throttle both mixing valves during the burn", key=prefix + "thr_on", disabled=L("throttle_time"),
                  help="Operate the engine mid-run: at the chosen moment both valves close part-way. "
                       "The chamber goes through a second transient to a new operating point."):
        frac = c.slider("When [% of the burn]", 20, 80, 50, 5, key=prefix + "thr_t") / 100
        lvl = c.slider("New opening [% of the set opening]", 20, 95, 60, 5, key=prefix + "thr_l") / 100
        t_thr = t_open + frac * (t_close - t_open)
        ramp = min(ramp, 0.45 * (t_close - t_thr), 0.45 * (t_thr - t_open))
        c.caption(f"Valves move to {100*lvl:.0f}% at t = {t_thr:.2f} s")

    cfg = FullEngineConfig(propellant=prop, nozzle=geom, chamber_volume=lstar * geom.At, ambient_pressure=pa,
                           p_fuel_supply=p_f, p_ox_supply=p_o, pump_efficiency=eta_p, fuel_valve=fv, ox_valve=ov,
                           valve_cda_fuel=vf, valve_cda_ox=vo, inj_cda_fuel=inj_f, inj_cda_ox=inj_o,
                           cooling=cooling, jacket=jacket, film_fraction=film, turbopump=tp,
                           m_fuel_tank0=mft, m_ox_tank0=mot, climb=climb, throttle_time=t_thr, throttle_level=lvl,
                           valve_open_time=t_open, valve_close_time=t_close, valve_ramp=ramp, t_end=t_end)

    # live prediction of where the engine will settle (algebraic flow balance, no ODE)
    op = steady_operating_point(cfg)
    if op is None:
        live.warning("With these settings the engine cannot run (no flow).")
    else:
        msg = (f"Predicted steady point:  O/F = {op['of']:.2f} · p_c = {op['p_c']/1e5:.1f} bar · "
               f"ṁ = {op['mdot_f'] + op['mdot_ox']:.2f} kg/s")
        if tp.active:
            msg += (f" · pumps {op['pump_power']/1e3:.0f} kW, turbine {op['turbine_power']/1e3:.0f} kW"
                    if np.isfinite(op["mdot_gg"]) else " · gas generator cannot close the power balance")
        live.info(msg)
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


def downloads(res, key):
    """CSV downloads of a run: full time history and the summary numbers."""
    with st.expander("⬇️ Download this run's data (CSV)"):
        a, b = st.columns(2)
        a.download_button("Time history (every output step)", export.to_csv(export.history_frame(res)),
                          file_name=f"{key}_time_history.csv", mime="text/csv", key=key + "_dl_hist")
        b.download_button("Summary (settings + design point)", export.to_csv(export.summary_frame(res)),
                          file_name=f"{key}_summary.csv", mime="text/csv", key=key + "_dl_sum")
        st.caption("Opens in Excel, MATLAB, or pandas (pd.read_csv). Columns carry their units.")


def climb_section(res, key):
    if not getattr(res.config, "climb", None):
        return
    st.markdown("#### Climb through the atmosphere")
    st.plotly_chart(plots.climb_history(res), key=key + "_climb")
    st.caption("A fixed nozzle is only ideally expanded at one altitude (where pe = pa). Below it the nozzle is "
               "over-expanded and the exit flow is squeezed by oblique shocks; if pe falls under ~0.4·pa the flow "
               "would separate from the wall. Above it the nozzle is under-expanded and Isp keeps rising as pa drops.")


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
        st.caption(f"t = {res.t[k]:.3f} s · {res.regime[k]}" + altitude_note(res, k))
        st.plotly_chart(diagram.basic_schematic(res, k), key=key + "_sch")
        prof = nozzle_profile(res.p_c[k], res.T_c[k], res.pa[k], cfg.gas, cfg.nozzle, n=150)
        st.plotly_chart(plots.nozzle_distributions(prof), key=key + "_dist")
    inspect()

    st.markdown("#### Time histories")
    st.plotly_chart(plots.time_history([res], ["this run"]), key=key + "_th")
    if cfg.feed_mode == "blowdown":
        st.plotly_chart(plots.tank_history(res), key=key + "_tank")
    climb_section(res, key)
    basic_energy_section(res, key)
    steady_section(res, key)
    with st.expander("Validation: conservation & consistency checks"):
        validation_table(validation.run_all(res))
    downloads(res, key)


def altitude_note(res, k):
    return (f" · altitude {res.altitude[k]/1000:.1f} km, pa = {res.pa[k]/1e5:.4f} bar"
            if getattr(res.config, "climb", None) else "")


def show_full(res, key="full"):
    cfg = res.config
    k0 = res.steady_index()
    s = res.summary()
    m = st.columns(6)
    m[0].metric("Thrust", f"{s['Thrust [kN]']:.2f} kN")
    gg = cfg.turbopump.cycle == "gas_generator"
    m[1].metric("Isp", f"{s['Isp [s]']:.1f} s", f"system {s['System Isp [s]']:.1f} s (incl. GG)" if gg else None,
                delta_color="off")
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
        st.caption(f"t = {res.t[k]:.3f} s · {res.regime[k]}" + altitude_note(res, k))
        st.plotly_chart(diagram.full_schematic(res, k), key=key + "_sch")
        a, b = st.columns([3, 2])
        a.markdown("**Through the wall** — hot gas → wall → fuel")
        a.plotly_chart(plots.jacket_profiles(res.jackets[k], cfg.jacket, cfg.propellant.fuel, cfg.cooling == "regen"),
                       key=key + "_jac")
        b.markdown("**Where the power goes**")
        b.plotly_chart(plots.energy_bars(res, k), key=key + "_en")
        b.caption("The heat the wall takes from the gas returns to the chamber in the fuel, so regenerative "
                  "cooling costs pump power (pressure drop), not energy.")
        prof = nozzle_profile(res.p_c[k], res.T_c[k], res.pa[k], res.gases[k], cfg.nozzle, n=150)
        st.plotly_chart(plots.nozzle_distributions(prof), key=key + "_dist")
    inspect()

    st.markdown("#### Time histories")
    st.plotly_chart(plots.engine_history(res), key=key + "_hist")
    climb_section(res, key)
    power_section(res, key)
    full_energy_section(res, key)
    steady_section(res, key)

    st.markdown("#### Mixture-ratio performance map")
    fig, _, _ = plots.of_sweep(cfg.propellant, res.p_c[k0], res.pa[k0], cfg.nozzle, res.of_in[k0])
    st.plotly_chart(fig, key=key + "_of")
    st.caption(f"Isp this engine would give at each O/F, at the same chamber pressure ({res.p_c[k0]/1e5:.1f} bar) and nozzle."
               + (" Film-cooling fuel is not included: it does not burn." if cfg.film_fraction > 0 else ""))

    with st.expander("Component table (steady part of the burn)"):
        fuel, ox = cfg.propellant.fuel, cfg.propellant.ox
        rows = [
            ("Fuel pump", "SSSF", f"{res.mdot_f[k0]:.2f} kg/s, 3 → {cfg.p_fuel_supply/1e5:.0f} bar"),
            ("LOX pump", "SSSF", f"{res.mdot_ox[k0]:.2f} kg/s, 3 → {cfg.p_ox_supply/1e5:.0f} bar"),
            ("Both pumps", "SSSF", f"shaft power {res.pump_power[k0]/1e3:.1f} kW"),
            ("Turbine", "SSSF", f"{CYCLES[cfg.turbopump.cycle]}: {res.turbine_power[k0]/1e3:.1f} kW, "
                                f"PR {cfg.turbopump.pressure_ratio:.2f}"
                                + (f", GG flow {res.mdot_gg[k0]:.3f} kg/s" if cfg.turbopump.cycle == "gas_generator" else "")),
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
        st.dataframe(pd.DataFrame(rows, columns=["Component", "Type", "Operating condition"]), hide_index=True)
    with st.expander("Validation: conservation & consistency checks"):
        validation_table(validation.engine_checks(res))
    downloads(res, key)


def full_energy_section(res, key):
    """Part F energy balance for the whole Full Engine run (chamber first law + where the energy went)."""
    st.markdown("#### Energy balance over the run")
    eb = performance.engine_energy_balance(res)
    a, b = st.columns([3, 2])
    a.plotly_chart(plots.engine_energy_bars(eb), key=key + "_eb")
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
    a, b = st.columns([3, 2])
    a.plotly_chart(plots.power_balance_history(res), key=key + "_pwr")
    b.latex(r"\dot W_{turbine} = \eta_t\,\dot m_t\,c_p T_{in}\left[1-PR^{-(\gamma-1)/\gamma}\right]")
    b.latex(r"\eta_m \dot W_{turbine} = \dot W_{pumps} = \sum \dot m\,\Delta p / (\rho\,\eta_p)")
    if cfg.turbopump.cycle == "gas_generator":
        d = DRIVE_GASES[cfg.propellant.name]
        frac = 100 * res.mdot_gg[k] / max(res.mdot_gg[k] + res.mdot_in[k], 1e-12)
        b.markdown(f"- Gas generator burns **{res.mdot_gg[k]:.3f} kg/s** ({frac:.1f}% of all propellant) at "
                   f"O/F {d['gg_of']:.2f}, {cfg.turbopump.T_inlet:.0f} K\n"
                   f"- Engine Isp **{res.isp[k]:.1f} s** → system Isp **{res.isp_system[k]:.1f} s** once the dumped "
                   "turbine exhaust is counted")
        b.caption("Open cycle: the turbine gas does no useful work after the turbine, so every kg of it lowers the "
                  "whole engine's Isp. Higher turbine pressure ratio or inlet temperature → less GG flow.")
    else:
        margin = delivered_power(cfg, res.turbine_power[k]) - res.pump_power[k]
        b.markdown(f"- Fuel enters the turbine at **{res.T_fuel_inj[k]:.0f} K** (heated in the jacket)\n"
                   f"- Turbine **{res.turbine_power[k]/1e3:.1f} kW** × η_m {cfg.turbopump.mechanical_efficiency:.2f} "
                   f"= {delivered_power(cfg, res.turbine_power[k])/1e3:.1f} kW to the shaft, pumps need "
                   f"**{res.pump_power[k]/1e3:.1f} kW**: "
                   + ("**cycle closes** ✅" if margin >= 0 else "**cycle does not close** ❌"))
        b.caption("Closed cycle: no propellant is dumped, but the turbine can only use the heat the jacket picks up, "
                  "which limits how high the chamber pressure can go.")


def save_button(col, res, key, default_label=None):
    n = len(ss.saved_runs) + 1
    label = col.text_input("Label", default_label or f"Run {n}", label_visibility="collapsed", key=f"{key}_lbl{n}")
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
| **Investigations Lab** | The five report investigations (O/F, cooling, channels, expansion vs altitude, L*) with plots and CSV/JSON downloads. |
| **Validation & Benchmarks** | Textbook, NASA CEA and standard-atmosphere benchmarks, a conservation suite over 15 engines, and a live solver-tolerance study. |
| **Sweep Mode** | Vary one Full Engine input over a range and plot how Isp, thrust, wall temperature, pump power… respond. Export the table as CSV. |
| **Comparison Mode** | Save runs from either lab and overlay them. |
| **Assumptions** | The modeling assumptions behind every component. |

**Free Play** means every parameter is yours to change, with no objectives or score: explore, then save runs
to Comparison Mode. **Mission Mode** locks part of the design and scores what you do with the rest.

**Transient control volumes** (mass and energy stored, changing in time): propellant tanks, combustion chamber.
**Steady-flow devices** (solved quasi-steadily each instant): pumps, turbine, valves, cooling-jacket heat exchanger,
injector, nozzle.

Every run can be downloaded as CSV (time history + summary) from the bottom of its results.
""")


def page_basic():
    st.header("Free Play · Basic Lab — chamber + nozzle")
    st.caption("Free Play: every slider is unlocked and there is no score. Try a design, run it, save it for comparison.")
    cfg = basic_controls("fp_")
    b1, b2, b3 = st.columns(3)
    if b1.button("🔥 Run simulation", type="primary"):
        with st.spinner("Integrating chamber ODEs…"):
            ss.last_basic = run_basic(cfg)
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
            ss.last_full = run_full(cfg)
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
                res = run_full(cfg) if full else run_basic(cfg)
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
    a, b = st.columns([1, 2])
    save_button(a, res, "ms_" + key, f"{mis.title.split(' · ')[0]} · attempt {n_try}"
                + (" ✅" if out.passed else " ❌"))
    b.caption("Save a failing and a passing attempt, then open Comparison Mode to see exactly what changed.")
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
    st.download_button("⬇️ Download this table (CSV)", export.to_csv(table.reset_index(names="Quantity")),
                       file_name="comparison.csv", mime="text/csv", key="cmp_dl")
    with st.expander("Run settings and design-point values"):
        settings = {}
        for lab, r in zip(chosen, runs):
            for name, v in r.summary().items():
                settings.setdefault(name, {})[lab] = fmt(v)
        st.dataframe(pd.DataFrame(settings).T.reindex(columns=chosen).fillna("—"))
    if st.button("Clear saved runs"):
        ss.saved_runs = []
        st.rerun()


def page_sweep():
    st.header("Sweep Mode · one input, many engines")
    st.caption("The sidebar sets the baseline Full Engine. Pick one input to vary; every other setting stays as in the "
               "sidebar. Each point is the steady operating point (algebraic flow balance, no ODE), so sweeps are fast.")
    cfg = full_controls("sw_")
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
        st.info("Pick a gas-generator or expander cycle in the sidebar first: with no turbine this input does nothing.")
    metrics_all = sweep.STEADY_METRICS + (sweep.TRANSIENT_METRICS if transient else [])
    default = ["Isp [s]", "Thrust [kN]", "Max wall temperature [K]", "Pump power [kW]"]
    metrics = st.multiselect("Plot", metrics_all, default=default + (["Rise time to 90% p_c [ms]"] if transient else []),
                             key="sw_metrics")
    vals = tuple(np.unique(np.round(np.linspace(lo, hi, n), 6)))
    if p.integer:
        vals = tuple(sorted({int(round(v)) for v in vals}))
    with st.spinner(f"Solving {len(vals)} operating points…" + (" (with transients)" if transient else "")):
        rows = run_sweep_cached(cfg, param, vals, transient)
    st.caption(f"Sidebar value of this input: **{cur:g}**" if param != "Altitude [km]" else
               "Altitude replaces the sidebar ambient pressure for every point.")
    if metrics:
        limits = {"Max wall temperature [K]": (cfg.jacket.T_wall_limit, "wall limit"),
                  "Fuel out of jacket [K]": (cfg.propellant.fuel.T_limit, "fuel limit")}
        st.plotly_chart(plots.sweep_figure(rows, param, metrics, limits), key="sw_fig")
    bad = [r[param] for r in rows if not r["Channels fit"]]
    if bad:
        st.warning(f"Cooling channels do not fit around the throat at {param} = {', '.join(f'{v:g}' for v in bad)}.")
    df = export.rows_frame(rows)
    st.dataframe(df, hide_index=True)
    st.download_button("⬇️ Download sweep (CSV)", export.to_csv(df), file_name="sweep.csv", mime="text/csv",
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
                "runs faster (higher h_c), but each channel serves a wider strip of wall and Δp ∝ v² climbs. More "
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
                             f"({b['isp']:.1f} s)" + (": in vacuum p_a = 0, so a bigger nozzle always helps "
                                                       "(limited in practice by size and weight)" if b["pa_bar"] == 0
                                                       else ""))
            else:
                lines.append(f"{a}: best ε = {b['eps']} → {b['isp']:.1f} s")
        text = ("At each altitude with air around it, Isp peaks near the expansion ratio where exit pressure "
                "matches ambient (p_e = p_a), and that best ε grows as p_a falls. ✕ markers flag separation risk "
                "(p_e < 0.4 p_a).  \n" + "  \n".join(lines))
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


def page_investigations():
    st.header("Investigations Lab · the five report investigations")
    st.caption("Each investigation runs the physics core at the app's default Full Engine settings (LOX/methane, "
               "62 mm throat, ε = 6, L* = 1.1 m) and changes one thing. These are the same numbers "
               "tools/run_investigations.py writes for the report. Use Sweep Mode to explore your own baseline.")
    names = list(investigations.INVESTIGATIONS)
    tabs = st.tabs(names)
    for name, tab in zip(names, tabs):
        with tab:
            with st.spinner("Running…"):
                d = run_investigation(name)
            fig, text, tables = _inv_tables(name, d)
            st.plotly_chart(fig, key="inv_fig_" + name[0])
            st.markdown("**What it shows:** " + text)
            cols = st.columns(len(tables) + 1)
            for col, (tname, df) in zip(cols, tables.items()):
                col.download_button(f"⬇️ {tname}.csv", export.to_csv(df), file_name=f"investigation{name[0]}_{tname}.csv",
                                    mime="text/csv", key=f"inv_csv_{name[0]}_{tname}")
            cols[-1].download_button("⬇️ all data (JSON)",
                                     json.dumps(d, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)),
                                     file_name=f"investigation{name[0]}.json", mime="application/json",
                                     key=f"inv_json_{name[0]}")
            with st.expander("Data table"):
                for tname, df in tables.items():
                    st.caption(tname)
                    st.dataframe(df, hide_index=True)
            st.caption("Tip: the camera icon on each chart (top right, on hover) saves it as a PNG for the report.")


# ---------------------------------------------------------------- Validation & Benchmarks
def _bench_table(rows):
    df = pd.DataFrame(rows)
    df["Pass"] = df["Pass"].map(lambda v: "✅" if v else "❌")
    return df


def page_validation():
    st.header("Validation & Benchmarks")
    st.caption("Section 6 of the project brief: thermodynamic relationships, mass and energy conservation and "
               "solver-setting stability, with quantitative evidence.")

    st.markdown("#### 1 · Gas dynamics vs published γ = 1.4 tables")
    st.dataframe(_bench_table(validation.gas_dynamics_benchmarks()), hide_index=True)
    st.markdown("#### 2 · Combustion table vs NASA CEA")
    st.dataframe(_bench_table(validation.combustion_benchmarks()), hide_index=True)
    st.caption("The model's c* is frozen-γ (calorically perfect gas), which is why it sits a few % under CEA's "
               "equilibrium value.")
    st.markdown("#### 3 · Standard atmosphere vs the 1976 tables")
    st.dataframe(_bench_table(validation.atmosphere_benchmarks()), hide_index=True)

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
        st.dataframe(df.assign(Pass=df["Pass"].map(lambda v: "✅" if v else "❌")), hide_index=True)
        st.download_button("⬇️ conservation_suite.csv", export.to_csv(df), file_name="conservation_suite.csv",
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
            st.dataframe(_bench_table(ss[k]), hide_index=True)


def page_assumptions():
    st.header("Modeling assumptions")
    st.markdown(r"""
**Gas** — calorically perfect ideal gas. In the Full Engine Lab its $\gamma$, molar mass $M$, and flame temperature come from
a chemical-equilibrium table versus mixture ratio $O/F$ (Cantera, GRI-Mech 3.0 thermo, liquid reactants, 50 bar);
composition is frozen through the nozzle.

**Combustion** — instantaneous and complete to equilibrium on injection; no kinetics, droplets or ignition delay.
Outside the tabulated $O/F$ range the excess propellant is treated as inert.

**Chamber & tanks (transient control volumes)** — uniform state, negligible velocity (static = stagnation),
kinetic/potential energy neglected. Liquid propellants are incompressible with constant properties.

**Pumps (SSSF)** — incompressible, $\dot{W} = \dot{m}\,\Delta p / (\rho \eta)$; discharge pressure is set directly. Tank pressure 3 bar.

**Turbopump (SSSF)** — optional power cycle that drives the pumps. Turbine: adiabatic ideal gas with shaft power balance:

$$w_t = \eta_t\,c_p\,T_{\mathrm{in}}\left[1 - \mathrm{PR}^{-(\gamma - 1)/\gamma}\right], \qquad \eta_m\,\dot{W}_{\mathrm{turbine}} = \dot{W}_{\mathrm{pumps}}$$

*Gas generator*: extra propellant burnt fuel-rich (representative drive-gas
properties), drawn from the tanks and dumped; sized each instant so delivered turbine power equals pump power; its exhaust thrust is
neglected. *Expander*: jacket-heated fuel (treated as ideal-gas vapour for the turbine, liquid for the line
hydraulics) expands through a fixed pressure ratio $\mathrm{PR}$ in the fuel line. Power balance only: no shaft inertia, the pump
pressures stay as set and the app reports whether the turbine could sustain them.

**Mixing valves & injector (SSSF)** — orifices, $\Delta p = \dot{m}^2 / \left[2\rho\,(C_d A)^2\right]$; valve opening scales the area linearly.
An optional mid-burn event closes both valves to a set fraction of their opening over one stroke time.

**Cooling jacket (SSSF heat exchanger)** — 1-D radial resistances: Bartz gas-side coefficient $h_g$, wall conduction $t/k$,
Dittus–Boelter coolant side $h_c$ with rib fin effect; Darcy friction for pressure drop; constant coolant properties,
no boiling. Wall is quasi-steady (thin liner responds in ~10 ms). All wall heat is charged to the chamber and
returned by the fuel, so it cancels in the chamber energy balance. Bartz is known to over-predict throat flux.

**Film cooling** — a share $F$ of the fuel is sprayed on the wall and does not burn: the core burns at a leaner $O/F$
and the film joins the chamber gas as inert vapour (this is its $I_{\mathrm{sp}}$ cost). The wall sees an effective recovery
temperature decaying with wetted distance $s$ from the injector (a simplified correlation for trends, not design):

$$T_{\mathrm{aw,eff}} = T_{\mathrm{aw}} - \eta_f\,(T_{\mathrm{aw}} - T_{\mathrm{film}}), \qquad \eta_f = \frac{1}{1 + 0.05\,(s / D_t)\,F^{-0.8}}$$

**Nozzle (SSSF)** — 1-D, steady, adiabatic, isentropic except one normal shock; quasi-steady coupling to the
chamber (nozzle residence time $\ll$ chamber filling time); separation flagged ($p_e < 0.4\,p_a$), not modeled. Conical divergence loss:
momentum thrust $\times\ \lambda = (1 + \cos\alpha)/2$ (switchable in the sidebar).

**Atmosphere** — U.S. Standard Atmosphere 1976 to 86 km (vacuum above). A *climb* is a prescribed linear altitude
rise while the valves are open: a time-compressed ascent with no vehicle dynamics.

**Basic Lab hot-gas presets** — flame temperature $T_{\mathrm{flame}}$, molar mass $M$, and $\gamma$ from the same Cantera equilibrium table as the
Full Engine Lab, at a typical mixture ratio $O/F$.

**No reverse flow** through valves, injector or nozzle.

**Numerics** — ODEs with SciPy BDF (implicit, for stiff systems), integrated piecewise across valve events; nozzle regimes from closed-form
relations + Brent root finding; steady operating point from an algebraic flow balance.
""")


PAGES = {"Main Menu": page_menu, "Free Play · Basic Lab": page_basic, "Free Play · Full Engine Lab": page_full,
         "Mission Mode": page_missions, "Sweep Mode": page_sweep, "Investigations Lab": page_investigations,
         "Comparison Mode": page_compare, "Validation & Benchmarks": page_validation, "Assumptions": page_assumptions}
page = st.sidebar.radio("Module", list(PAGES))
page_scoreboard_sidebar()
st.sidebar.divider()
PAGES[page]()
