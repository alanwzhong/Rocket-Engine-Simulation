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
    goals: list = field(default_factory=list)      # objectives shown BEFORE an attempt (plain language)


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
        _le("Rise time to 90% of steady chamber pressure", 1000 * t_rise, 1000 * LIMIT, "ms", "{:.2f}"),
        _ge("Characteristic length L* = Vc / At", L_star, 1.0, "m", "{:.2f}"),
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
                    "Wall too hot? Narrower channels raise coolant velocity and $h_c$, "
                    "at the cost of $\\Delta p \\propto v^2$. "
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


def _best_isp_at(res, k):
    """Best Isp over the propellant's O/F range at the run's chamber pressure and back pressure."""
    c = res.config
    prop = c.propellant
    ofs = np.linspace(prop.of_min, prop.of_max, 60)
    isps = [solve_nozzle(res.p_c[k], prop.flame_temperature(o), res.pa[k], prop.products(o), c.nozzle).isp for o in ofs]
    return max(isps), float(ofs[int(np.argmax(isps))])


EXPANDER_THRUST = 17.0


def _eval_expander(res):
    c = res.config
    k = res.steady_index()
    burn = res.full_burn()
    delivered = c.turbopump.mechanical_efficiency * res.turbine_power
    margin = float(np.min((delivered - res.pump_power)[burn])) / 1e3 if burn.any() else -1e9
    F = float(res.thrust[k])
    objs = [_ge("Thrust", F / 1e3, EXPANDER_THRUST, "kN"),
            _ge("Turbine power left over after driving the pumps (worst moment)", margin, 0.0, "kW")]
    objs += _full_limits(res)
    best, _ = _best_isp_at(res, k)
    eta = float(res.isp[k]) / best if best > 0 else 0.0
    return _finish(objs, 100 * eta,
                   f"Isp {res.isp[k]:.1f} s ÷ best this engine can reach {best:.1f} s = {100*eta:.1f}%",
                   ["The turbine only gets the heat the jacket picks up. A hotter fuel gives more turbine power, "
                    "but methane must stay under 500 K.",
                    "More fuel flow (higher fuel pump pressure) cools the wall and the fuel, but the pumps then need "
                    "more power. What else sets how much power the turbine extracts?",
                    "Turbine power: "
                    "$\\dot W_t = \\eta_t\\,\\dot m\\,c_p T_{in}\\left[1 - PR^{-(\\gamma-1)/\\gamma}\\right]$."])


KEROSENE_THRUST, KEROSENE_ISP = 18.5, 266.5


def _eval_kerosene(res):
    k = res.steady_index()
    F, isp = float(res.thrust[k]), float(res.isp[k])
    objs = [_ge("Thrust", F / 1e3, KEROSENE_THRUST, "kN"), _ge("Isp", isp, KEROSENE_ISP, "s")] + _full_limits(res)
    twg = float(res.T_wg_max[res.full_burn()].max()) if res.full_burn().any() else float("inf")
    limit = res.config.jacket.T_wall_limit
    return _finish(objs, max(0.0, min(100.0, 50 + 50 * (isp - KEROSENE_ISP) / 1.0 + 0.1 * (limit - twg))),
                   f"50 + 50 per second of Isp above {KEROSENE_ISP} s + 0.1 per kelvin of wall margin (capped at 100)",
                   ["Kerosene is a poor coolant (low c_p) and cokes above 560 K. Film cooling shields the wall from "
                    "the hot gas, but film fuel does not burn.",
                    "Too much film costs Isp; too little leaves the wall too hot. Is there another way to move heat "
                    "through the copper faster?",
                    "Gas-side wall temperature = coolant-side temperature + q″·t/k."])


IMPOSSIBLE_THRUST, IMPOSSIBLE_ISP = 26.0, 302.0


def _eval_impossible(res):
    burn = np.where(res.full_burn())[0]
    if burn.size == 0:
        burn = np.array([res.steady_index()])
    used = res.total_propellant()
    isp_sys = res.total_impulse / (used * G0) if used > 0 else 0.0
    k0 = int(burn[0])
    sep = float(np.min(res.pe[burn] / np.maximum(res.pa[burn], 1.0)))
    full = all(res.regime[i].startswith(RUNNING_FULL) for i in burn)
    objs = [
        _ge("Thrust at lift-off", res.thrust[k0] / 1e3, IMPOSSIBLE_THRUST, "kN"),
        _ge("Average SYSTEM Isp over the climb (incl. gas-generator propellant)", isp_sys, IMPOSSIBLE_ISP, "s"),
        _ge("No flow separation at any altitude (lowest pe / pa)", sep, 0.40, "", "{:.2f}"),
        Objective("Nozzle flowing full all the way up", "supersonic exit, no internal shock",
                  "yes" if full else "no", full),
    ] + _full_limits(res)[:4]
    return _finish(objs, max(0.0, min(100.0, 100 * (isp_sys - 295.0) / (IMPOSSIBLE_ISP + 3.0 - 295.0))),
                   f"System Isp {isp_sys:.1f} s on a scale from 295 s (0) to {IMPOSSIBLE_ISP + 3:.0f} s (100)",
                   ["Lift-off thrust ≈ Cf·p_c·A_t: a bigger throat with higher pump pressures gives more thrust.",
                    "Average Isp over a climb wants a bigger nozzle, but the sea-level exit pressure must stay above "
                    "0.4 atm.",
                    "The gas generator dumps propellant. Every kg it saves raises system Isp: what makes each kg of "
                    "turbine gas do more work?"])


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
        solution={"mdot_feed": 7.0, "expansion_ratio": 6.0},
        goals=["Steady thrust ≥ 15 kN", "Chamber pressure ≤ 60 bar", "Supersonic nozzle exit (no internal shock)",
               "No flow separation: exit pressure ≥ 0.4 × ambient"]),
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
                  "expansion_ratio": 60.0},
        goals=[f"Total impulse ≥ {RCS_IMPULSE:.0f} N·s in 6 s", "Tank pressure ≤ 300 bar", "Tank volume ≤ 60 L"]),
    "startup": Mission(
        "startup", "3 · Fast Start-Up Transient (Basic Lab)",
        "Bring the chamber from ambient to 90% of its steady pressure (which must be 20–60 bar) within 5 ms of the "
        "valve opening, while keeping L* = Vc/At at 1.0 m or more. "
        "**You control:** mass flow, chamber volume, throat diameter.",
        locked={"gas": RP1_PRODUCTS, "feed_mode": "pump", "ambient_pressure": 101325.0,
                "T_feed": GASES[RP1_PRODUCTS].T_typical, "valve_open_time": 0.01, "valve_close_time": 0.12, "t_end": 0.15},
        evaluate=_eval_startup,
        hints=["Chamber volume is a transient storage term.",
               "Filling time $\\tau = m/\\dot m = L^*/(\\Gamma\\sqrt{R T_0})$: it depends on $L^*$, not on $p_c$ "
               "(an adiabatic chamber fills about γ times faster than this)."],
        solution={"chamber_volume": 0.003},
        goals=["Reach 90% of steady chamber pressure within 5 ms", "L* = Vc/At ≥ 1.0 m",
               "Steady chamber pressure between 20 and 60 bar"]),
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
        solution={"ox_valve": 0.45},
        goals=["Isp within 1.5% of the best this engine can reach", "Thrust ≥ 15 kN",
               "Wall ≤ 800 K, methane ≤ 500 K, injector Δp ≥ 15% of p_c"]),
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
        solution={"p_fuel_supply": 110e5, "p_ox_supply": 90e5},
        goals=["Thrust ≥ 25 kN at sea level", "Regenerative cooling on",
               "Wall ≤ 800 K, methane ≤ 500 K, injector Δp ≥ 15% of p_c", "Tanks last the burn"]),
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
        solution={"expansion_ratio": 10.0},
        goals=[f"Average Isp over the climb ≥ {CLIMB_ISP:.0f} s", "Lift-off thrust ≥ 17 kN",
               "No flow separation at any altitude", "Wall, fuel and injector limits respected"]),
    "expander": Mission(
        "expander", "7 · Close the Loop (Expander Cycle)",
        f"No gas generator allowed: the turbine must run on methane heated in the cooling jacket. Keep at least "
        f"{EXPANDER_THRUST:.0f} kN of thrust, make the turbine supply all the pump power for the whole burn, and keep "
        "the copper wall and the methane under their limits. **You control:** pumps, turbine, valves, chamber, "
        "nozzle and cooling channels.",
        locked={"propellant": "LOX / Methane", "ambient_pressure": 101325.0, "cooling": "regen", "cycle": "expander",
                "valve_open_time": 0.05, "valve_close_time": 1.5, "t_end": 1.9},
        evaluate=_eval_expander, kind="full",
        hints=["Watch the 'turbine vs pumps' numbers in the live preview as you move sliders.",
               "Two limits pull against each other: the fuel must get hot enough to drive the turbine, but not "
               "hotter than 500 K."],
        solution={"p_fuel_supply": 90e5, "turbine_efficiency": 0.7},
        goals=[f"Thrust ≥ {EXPANDER_THRUST:.0f} kN", "Turbine power ≥ pump power for the whole burn",
               "Wall ≤ 800 K, methane ≤ 500 K, injector Δp ≥ 15% of p_c"]),
    "kerosene": Mission(
        "kerosene", "8 · Kerosene Under Fire (RP-1)",
        f"The backup engine burns kerosene, and its copper wall is cooking at over 1100 K. Get the wall under 800 K and "
        f"the kerosene under its 560 K coking limit, while keeping at least {KEROSENE_THRUST} kN and "
        f"{KEROSENE_ISP} s of Isp. **You control:** film cooling, cooling channels, wall thickness, pumps and valves.",
        locked={"propellant": "LOX / RP-1 (kerosene)", "ambient_pressure": 101325.0, "cooling": "regen",
                "material": "Copper alloy (CuCrZr)", "valve_open_time": 0.05, "valve_close_time": 1.5, "t_end": 1.9},
        evaluate=_eval_kerosene, kind="full",
        hints=["Film cooling is powerful but not free.", "Not every fix is about the coolant."],
        solution={"film_fraction": 0.15, "wall_thickness": 0.0006},
        goals=[f"Thrust ≥ {KEROSENE_THRUST} kN", f"Isp ≥ {KEROSENE_ISP} s", "Wall ≤ 800 K",
               "Kerosene ≤ 560 K (coking)", "Injector Δp ≥ 15% of p_c"]),
    "impossible": Mission(
        "impossible", "9 · The Impossible Engine",
        f"The flight engine: gas-generator cycle, lift-off from the pad and a 4 s climb to 30 km. It must lift off with "
        f"at least {IMPOSSIBLE_THRUST:.0f} kN and average {IMPOSSIBLE_ISP:.0f} s of SYSTEM Isp (counting the dumped "
        "gas-generator propellant), with no flow separation and every hardware limit respected. "
        "**You control:** everything that is not locked.",
        locked={"propellant": "LOX / Methane", "climb": (0.0, 30_000.0), "cooling": "regen", "cycle": "gas_generator",
                "valve_open_time": 0.05, "valve_close_time": 4.05, "t_end": 4.5},
        evaluate=_eval_impossible, kind="full",
        hints=["Every objective you have met in earlier chapters matters at once here.",
               "Use Sweep Mode to explore one variable at a time before you attempt it."],
        solution={"throat_diameter": 0.072, "expansion_ratio": 12.0, "p_fuel_supply": 110e5, "p_ox_supply": 90e5,
                  "pressure_ratio": 30.0, "turbine_inlet_temperature": 1000.0},
        goals=[f"Lift-off thrust ≥ {IMPOSSIBLE_THRUST:.0f} kN",
               f"Average system Isp over the 0 → 30 km climb ≥ {IMPOSSIBLE_ISP:.0f} s",
               "No flow separation at any altitude", "Wall, fuel, injector and tank limits respected"]),
}


# ---------------------------------------------------------------- building a run from mission choices
BASIC_DEFAULTS = {"pump": dict(mdot_feed=5.0, chamber_volume=0.01, throat_diameter=0.06, expansion_ratio=8.0),
                  "blowdown": dict(tank_p_init=200e5, tank_volume=0.05, valve_area=30e-6, chamber_volume=0.01,
                                   throat_diameter=0.008, expansion_ratio=20.0)}
CYCLE_DEFAULT_PR = {"gas_generator": 20.0, "expander": 1.4, "none": 20.0}


def mission_config(key, choices=None):
    """
    The configuration the app would build for mission `key` at its default slider values, with `choices`
    (player settings) applied. Used by the tests and tools to replay missions exactly as the app runs them.
    Full-engine choices may also name nozzle, turbopump and jacket settings by their slider meaning:
    throat_diameter, expansion_ratio, L_star, cycle, pressure_ratio, turbine_efficiency,
    turbine_inlet_temperature, mechanical_efficiency, n_channels, channel_width, channel_height,
    wall_thickness, material.
    """
    from core.nozzle import NozzleGeometry
    m = MISSIONS[key]
    kw = {k: v for k, v in m.locked.items()}
    kw.update(choices or {})
    if m.kind == "full":
        from core.combustion import PROPELLANTS
        from core.engine import FullEngineConfig
        from core.turbopump import Turbopump
        from core.cooling import CoolingJacket
        prop = PROPELLANTS[kw.pop("propellant", "LOX / Methane")]
        geom = NozzleGeometry(kw.pop("throat_diameter", 0.062), kw.pop("expansion_ratio", 6.0))
        kw.setdefault("chamber_volume", kw.pop("L_star", 1.1) * geom.At)
        cycle = kw.pop("cycle", "none")
        kw["turbopump"] = Turbopump(cycle, kw.pop("turbine_efficiency", 0.6),
                                    kw.pop("pressure_ratio", CYCLE_DEFAULT_PR[cycle]),
                                    kw.pop("turbine_inlet_temperature", 900.0), kw.pop("mechanical_efficiency", 0.95))
        jk = {name: kw.pop(name) for name in ("n_channels", "channel_width", "channel_height", "wall_thickness",
                                               "material") if name in kw}
        kw["jacket"] = CoolingJacket(**jk)
        return FullEngineConfig(prop, geom, **kw)
    from core.transient import EngineConfig
    d = dict(BASIC_DEFAULTS[kw["feed_mode"]])
    d.update(kw)
    geom = NozzleGeometry(d.pop("throat_diameter"), d.pop("expansion_ratio"))
    gas = GASES[d.pop("gas")]
    d.setdefault("T_feed", d.get("tank_T_init", 300.0))
    return EngineConfig(gas, geom, **d)


def run_mission(key, choices=None):
    """Simulate and evaluate a mission with the given player choices (no Streamlit)."""
    from core.engine import simulate_engine
    from core.transient import simulate
    cfg = mission_config(key, choices)
    m = MISSIONS[key]
    return m.evaluate(simulate_engine(cfg) if m.kind == "full" else simulate(cfg))
