"""
Mission mode. Each mission:
  * locks some parameters (the 'scenario'),
  * leaves others for the player to choose,
  * checks the run against a list of engineering OBJECTIVES (each reported pass/fail with numbers),
  * scores on ENGINEERING criteria (efficiency vs. ideal, margin, time) -- not arbitrary points.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable
import numpy as np

from core.gas import G0, GASES, RP1_PRODUCTS
from core.nozzle import solve_nozzle, critical_back_pressure_ratios

_trapz = getattr(np, "trapezoid", None) or np.trapz  # numpy 1.x / 2.x compatible


@dataclass
class Objective:
    name: str        # what must be achieved
    target: str      # requirement, as text
    actual: str      # what the run did, as text
    ok: bool


@dataclass
class MissionResult:
    passed: bool
    score: float                 # 0-100 (0 if any objective failed)
    objectives: list             # list[Objective]
    score_text: str = ""         # how the score was computed
    tips: list = field(default_factory=list)


@dataclass
class Mission:
    key: str
    title: str
    briefing: str
    locked: dict                 # config field -> value (plus "gas"/"propellant" preset names)
    evaluate: Callable
    hints: list = field(default_factory=list)
    kind: str = "basic"          # "basic" -> SimResult, "full" -> FullEngineResult
    solution: dict = field(default_factory=dict)   # one known passing set of player choices (used by tests)


def _finish(objs, score, score_text, tips):
    passed = all(o.ok for o in objs)
    return MissionResult(passed, min(float(score), 100.0) if passed else 0.0, objs, score_text, [] if passed else tips)


def _ge(name, value, limit, unit, fmt="{:.1f}"):
    return Objective(name, f"≥ {fmt.format(limit)} {unit}", f"{fmt.format(value)} {unit}", value >= limit)


def _le(name, value, limit, unit, fmt="{:.1f}"):
    return Objective(name, f"≤ {fmt.format(limit)} {unit}", f"{fmt.format(value)} {unit}", value <= limit)


# ---------------------------------------------------------------- helpers
def steady_window(res):
    """Indices of the second half of the burn (assumed near steady state)."""
    c = res.config
    t0 = c.valve_open_time + 0.5 * (c.valve_close_time - c.valve_open_time)
    return (res.t >= t0) & (res.t < c.valve_close_time)


def ideal_isp(res, k):
    """Isp of a perfectly expanded nozzle (same shape, same p0, T0, pa) at instant k: the scoring benchmark."""
    c = res.config
    p0, T0, pa = res.p_c[k], res.T_c[k], res.pa[k]
    if pa <= 0:
        return None
    gas = res.gases[k] if getattr(res, "kind", "") == "full" else c.gas
    for eps in np.geomspace(1.01, 400, 400):
        if critical_back_pressure_ratios(float(eps), gas.gamma)[2] * p0 <= pa:
            return solve_nozzle(p0, T0, pa, gas, replace(c.nozzle, expansion_ratio=float(eps))).isp
    return None


RUNNING_FULL = ("Ideally", "Over-expanded", "Under-expanded")


# ---------------------------------------------------------------- basic-lab missions
def _eval_booster(res):
    w = steady_window(res)
    k = int(np.where(w)[0][-1])
    F, isp = float(res.thrust[w].mean()), float(res.isp[w].mean())
    isp_id = ideal_isp(res, k) or isp
    pa = res.pa[k]
    objs = [
        _ge("Steady thrust", F / 1e3, 15.0, "kN"),
        _le("Peak chamber pressure", res.p_c.max() / 1e5, 60.0, "bar"),
        Objective("Supersonic nozzle exit", "no shock inside, throat choked", res.regime[k],
                  res.regime[k].startswith(RUNNING_FULL)),
        _ge("No flow separation (pe / pa)", res.pe[k] / pa, 0.40, "", "{:.2f}"),
    ]
    eta = isp / isp_id if isp_id > 0 else 0.0          # no flow -> no Isp (objectives fail anyway)
    return _finish(objs, 100 * eta, f"Isp {isp:.1f} s ÷ ideally-expanded Isp {isp_id:.1f} s = {100*eta:.1f}%",
                   ["Thrust ≈ Cf·p0·At, and p0 ∝ ṁ·√T0 / At: more mass flow raises chamber pressure and thrust.",
                    "If pe/pa is too low the nozzle is over-expanded: reduce the expansion ratio."])


RCS_IMPULSE = 6000.0


def _eval_rcs(res):
    I, used = res.total_impulse, float(res.M_out[-1])
    c = res.config
    isp_eff = I / (used * G0) if used > 0 else 0.0
    c_max = float(np.sqrt(2 * c.gas.cp * c.tank_T_init))     # infinite-expansion exhaust velocity
    eta = isp_eff * G0 / c_max
    objs = [
        _ge("Total impulse", I, RCS_IMPULSE, "N·s", "{:.0f}"),
        _le("Tank pressure rating", c.tank_p_init / 1e5, 300.0, "bar", "{:.0f}"),
        _le("Tank volume (packaging)", c.tank_volume * 1000, 60.0, "L", "{:.0f}"),
    ]
    return _finish(objs, 100 * eta,
                   f"Effective exhaust velocity {isp_eff*G0:.0f} m/s ÷ theoretical maximum √(2·cp·T0) = {c_max:.0f} m/s "
                   f"= {100*eta:.1f}%",
                   ["Impulse = gas mass expelled × exhaust velocity. Is all the gas getting out in 6 s?",
                    "A bigger throat or valve empties the tank faster; a larger expansion ratio raises exhaust velocity in vacuum."])


def _eval_startup(res):
    c = res.config
    w = steady_window(res)
    p_ss = float(res.p_c[w].mean())
    reached = np.where((res.t >= c.valve_open_time) & (res.p_c >= 0.9 * p_ss))[0]
    t_rise = float(res.t[reached[0]] - c.valve_open_time) if reached.size else float("inf")
    L_star = c.chamber_volume / c.nozzle.At
    LIMIT = 0.005
    objs = [
        _le("Rise time to 90% of steady p_c", 1000 * t_rise, 1000 * LIMIT, "ms", "{:.2f}"),
        _ge("Characteristic length L* = Vc/At", L_star, 1.0, "m", "{:.2f}"),
        _ge("Steady chamber pressure", p_ss / 1e5, 20.0, "bar"),
        _le("Steady chamber pressure ", p_ss / 1e5, 60.0, "bar"),
    ]
    return _finish(objs, max(0.0, 100 * (1 - t_rise / LIMIT)),
                   f"Margin under the limit: 1 − {1000*t_rise:.2f} ms ÷ {1000*LIMIT:.0f} ms",
                   ["The chamber is a storage volume: its filling time constant is m/ṁ = (pV/RT)/ṁ.",
                    "Smaller chamber volume fills faster — but L* must stay ≥ 1 m for complete combustion."])


# ---------------------------------------------------------------- full-engine missions
def _full_limits(res):
    """Hardware-limit objectives shared by the full-engine missions."""
    c = res.config
    k = res.steady_index()
    burn = res.full_burn()
    twg = float(res.T_wg_max[burn].max()) if burn.any() else float("inf")
    dp_frac = min(res.dp_inj_fuel[k], res.dp_inj_ox[k]) / max(res.p_c[k], 1.0)
    objs = [
        _le("Hottest wall temperature", twg, c.jacket.T_wall_limit, "K", "{:.0f}"),
        _le("Fuel temperature leaving the jacket", float(res.T_fuel_inj[k]), c.propellant.fuel.T_limit, "K", "{:.0f}"),
        _ge("Injector pressure drop ÷ chamber pressure", 100 * dp_frac, 15.0, "%"),
        Objective("Tanks last the whole burn", "no tank runs dry",
                  "ran dry" if any("ran dry" in w for w in res.warnings) else "ok",
                  not any("ran dry" in w for w in res.warnings)),
        Objective("Nozzle flowing full", "supersonic exit", res.regime[k], res.regime[k].startswith(RUNNING_FULL)),
    ]
    return objs


def _eval_mixture(res):
    c = res.config
    k = res.steady_index()
    prop = c.propellant
    ofs = np.linspace(prop.of_min, prop.of_max, 80)
    isps = [solve_nozzle(res.p_c[k], prop.flame_temperature(o), res.pa[k], prop.products(o), c.nozzle).isp
            for o in ofs]
    best, of_best = max(isps), float(ofs[int(np.argmax(isps))])
    isp, F = float(res.isp[k]), float(res.thrust[k])
    eta = isp / best if best > 0 else 0.0
    objs = [_ge("Isp ÷ best possible Isp", 100 * eta, 98.5, "%"), _ge("Thrust", F / 1e3, 15.0, "kN")] + _full_limits(res)
    rich = "too fuel-rich (O/F too low)" if res.of_in[k] < of_best else "too oxidizer-rich (O/F too high)"
    return _finish(objs, 100 * eta,
                   f"Isp {isp:.1f} s at O/F {res.of_in[k]:.2f} ÷ best {best:.1f} s (at O/F ≈ {of_best:.2f}) = {100*eta:.1f}%",
                   [f"The engine is running {rich}. See the mixture-ratio performance map below.",
                    "Closing the LOX mixing valve lowers O/F; it also lowers total flow, chamber pressure and thrust.",
                    "A leaner (higher O/F) flame is hotter, so the wall and the fuel in the jacket run hotter too."])


def _eval_cooling(res):
    k = res.steady_index()
    F = float(res.thrust[k])
    spec = res.pump_power[k] / 1e3 / max(F / 1e3, 1e-9)       # kW of pump power per kN of thrust
    spec = max(spec, 1e-12)                                    # zero flow: zero pump power, score irrelevant
    REF = 5.0
    objs = [_ge("Thrust", F / 1e3, 25.0, "kN"),
            Objective("Regenerative cooling in use", "jacket on", res.config.cooling, res.config.cooling == "regen")]
    objs += _full_limits(res)
    return _finish(objs, 100 * min(1.0, REF / spec),
                   f"Reference {REF:.1f} kW/kN ÷ your pump power per unit thrust {spec:.2f} kW/kN (capped at 100)",
                   ["Thrust ≈ Cf·p_c·A_t: raise pump pressures, or enlarge the throat (which also lowers heat flux).",
                    "Wall too hot? Narrower channels raise coolant velocity and h_c — at the cost of Δp ∝ v². "
                    "More channels slow the coolant (more flow area) but add rib fin area: there is an optimum count.",
                    "A thinner wall conducts better. Taller channels add fin area."])


CLIMB_ISP = 304.0


def _eval_climb(res):
    c = res.config
    burn = np.where(res.full_burn())[0]
    if burn.size == 0:
        burn = np.array([res.steady_index()])
    used = res.total_propellant()
    isp_avg = res.total_impulse / (used * G0) if used > 0 else 0.0
    k0 = int(burn[0])
    sep = float(np.min(res.pe[burn] / np.maximum(res.pa[burn], 1.0)))
    full = all(res.regime[i].startswith(RUNNING_FULL) for i in burn)
    objs = [
        _ge("Average Isp over the climb (impulse ÷ propellant)", isp_avg, CLIMB_ISP, "s"),
        _ge("No flow separation at any altitude (lowest pe / pa)", sep, 0.40, "", "{:.2f}"),
        _ge("Thrust at lift-off", res.thrust[k0] / 1e3, 17.0, "kN"),
        Objective("Nozzle flowing full all the way up", "supersonic exit, no internal shock",
                  "yes" if full else "no", full),
    ] + _full_limits(res)[:4]
    # benchmark: a nozzle that adapts to be ideally expanded at every altitude
    pick = burn[np.linspace(0, burn.size - 1, min(15, burn.size)).astype(int)]
    ideal = [ideal_isp(res, int(i)) for i in pick]
    ok = [(res.isp[i], iv) for i, iv in zip(pick, ideal) if iv]
    eta = float(np.mean([a / b for a, b in ok])) if ok else 0.0
    return _finish(objs, 100 * eta,
                   f"Your Isp ÷ Isp of an ideally expanded (altitude-adaptive) nozzle, averaged over the climb = {100*eta:.1f}%",
                   ["A small expansion ratio wastes Isp at altitude (under-expanded); a large one is over-expanded at "
                    "sea level and the flow separates when pe drops below about 0.4·pa.",
                    "Find the largest expansion ratio whose sea-level exit pressure is still above 0.4 atm."])


MISSIONS = {
    "booster": Mission(
        "booster", "1 · Sea-Level Booster (Basic Lab)",
        "Design a LOX/RP-1 booster that delivers at least 15 kN of steady thrust at sea level with a fully "
        "supersonic, non-separated nozzle and chamber pressure no higher than 60 bar. "
        "**You control:** mass flow, chamber volume, throat diameter, expansion ratio.",
        locked={"gas": RP1_PRODUCTS, "feed_mode": "pump", "ambient_pressure": 101325.0,
                "T_feed": GASES[RP1_PRODUCTS].T_typical, "valve_open_time": 0.05, "valve_close_time": 1.05, "t_end": 1.5},
        evaluate=_eval_booster,
        hints=["Thrust ≈ Cf · p0 · At. Which sliders set p0?", "Match exit pressure to ambient for the best Isp."],
        solution={"mdot_feed": 7.0, "expansion_ratio": 6.0}),
    "rcs": Mission(
        "rcs", "2 · Cold-Gas Thruster in Vacuum (Basic Lab)",
        f"A nitrogen blowdown thruster in vacuum must deliver at least {RCS_IMPULSE:.0f} N·s of total impulse in a "
        "6 s burn, from a tank no larger than 60 L and rated to 300 bar. "
        "**You control:** tank pressure and volume, valve area, throat diameter, expansion ratio.",
        locked={"gas": "Nitrogen (cold gas)", "feed_mode": "blowdown", "ambient_pressure": 0.0,
                "tank_T_init": 300.0, "valve_open_time": 0.05, "valve_close_time": 6.05, "t_end": 6.5},
        evaluate=_eval_rcs,
        hints=["Isp in vacuum keeps rising with expansion ratio, with diminishing returns.",
               "Impulse ≈ gas mass expelled × exhaust velocity."],
        solution={"tank_p_init": 300e5, "tank_volume": 0.06, "valve_area": 100e-6, "throat_diameter": 0.010,
                  "expansion_ratio": 60.0}),
    "startup": Mission(
        "startup", "3 · Fast Start-Up Transient (Basic Lab)",
        "Bring the chamber from ambient to 90% of its steady pressure (which must be 20–60 bar) within 5 ms of the "
        "valve opening, while keeping L* = Vc/At at 1.0 m or more. "
        "**You control:** mass flow, chamber volume, throat diameter.",
        locked={"gas": RP1_PRODUCTS, "feed_mode": "pump", "ambient_pressure": 101325.0,
                "T_feed": GASES[RP1_PRODUCTS].T_typical, "valve_open_time": 0.01, "valve_close_time": 0.12, "t_end": 0.15},
        evaluate=_eval_startup,
        hints=["Chamber volume is a transient storage term.",
               "Filling time τ = m/ṁ = L*/(Γ·√(R·T0)): it depends on L*, not on p_c "
               "(an adiabatic chamber fills about γ times faster than this)."],
        solution={"chamber_volume": 0.003}),
    "mixture": Mission(
        "mixture", "4 · Mixture-Ratio Tuning (Full Engine)",
        "The pumps on this LOX/methane engine are fixed (fuel 60 bar, LOX 85 bar). With both mixing valves wide "
        "open it runs oxidizer-rich: hot, inefficient and overheating its wall. Bring Isp within 1.5% of the best "
        "this engine can reach, keep at least 15 kN of thrust, and respect every hardware limit. "
        "**You control:** the two mixing valves (and anything else that is not locked).",
        locked={"propellant": "LOX / Methane", "ambient_pressure": 101325.0, "cooling": "regen",
                "p_fuel_supply": 60e5, "p_ox_supply": 85e5,
                "valve_open_time": 0.05, "valve_close_time": 1.5, "t_end": 1.9},
        evaluate=_eval_mixture, kind="full",
        hints=["Watch the blue 'Predicted steady point' box under the valve sliders as you move them.",
               "Peak Isp is fuel-rich of peak flame temperature: lighter exhaust molecules move faster."],
        solution={"ox_valve": 0.45}),
    "cooling": Mission(
        "cooling", "5 · Keep It Cool at 25 kN (Full Engine)",
        "Uprate the LOX/methane engine to at least 25 kN at sea level. More chamber pressure means more wall heat "
        "flux (h_g ∝ p_c^0.8), so the cooling jacket must keep the copper wall under 800 K and the methane under "
        "its limit. **You control:** pump pressures, valves, throat, cooling-channel geometry, wall thickness.",
        locked={"propellant": "LOX / Methane", "ambient_pressure": 101325.0, "cooling": "regen",
                "material": "Copper alloy (CuCrZr)", "valve_open_time": 0.05, "valve_close_time": 1.5, "t_end": 1.9},
        evaluate=_eval_cooling, kind="full",
        hints=["Thrust ≈ Cf·p_c·A_t: raise pump pressures, or enlarge the throat.",
               "Score rewards low pump power per kN: pressure drop is paid for by the pumps."],
        solution={"p_fuel_supply": 110e5, "p_ox_supply": 90e5}),
    "climb": Mission(
        "climb", "6 · Climb-Out Nozzle (Full Engine)",
        "This LOX/methane engine fires for 4 s while the vehicle climbs from sea level to 25 km (a prescribed, "
        "time-compressed ascent through the standard atmosphere). Pick a single fixed nozzle that averages at least "
        f"{CLIMB_ISP:.0f} s of Isp over the climb, gives at least 17 kN at lift-off, and never lets the flow separate. "
        "**You control:** the nozzle (expansion ratio, throat) and anything else that is not locked.",
        locked={"propellant": "LOX / Methane", "climb": (0.0, 25_000.0), "cooling": "regen",
                "valve_open_time": 0.05, "valve_close_time": 4.05, "t_end": 4.5},
        evaluate=_eval_climb, kind="full",
        hints=["Watch the regime change during the burn: over-expanded at lift-off, ideally expanded part-way up, "
               "under-expanded at the top.",
               "Summerfield criterion: the flow separates once the exit pressure falls below about 40% of ambient."],
        solution={"expansion_ratio": 10.0}),
}
