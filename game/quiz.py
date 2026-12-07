"""
Investigations Lab quizzes: read the charts, name the major finding, answer follow-up questions.

Every question is built from the investigation's own data (core/investigations.py), so the correct
answer always matches what the charts show, even if the physics model changes. Options are shuffled
deterministically per question so the right answer is not always in the same place.
No Streamlit imports.
"""
from __future__ import annotations

from dataclasses import dataclass
import random

POINTS = 10


@dataclass(frozen=True)
class Question:
    qid: str
    prompt: str
    options: tuple          # display strings
    answer: int             # index of the correct option in `options`
    explanation: str
    major: bool = False     # the "what is the major finding?" question (worth double)

    @property
    def points(self):
        return 2 * POINTS if self.major else POINTS


def _q(qid, prompt, correct, wrong, explanation, major=False):
    opts = [correct] + [w for w in wrong if w != correct]
    random.Random(qid).shuffle(opts)
    return Question(qid, prompt, tuple(opts), opts.index(correct), explanation, major)


def _nearest_other(values, exclude, fmt):
    """Formatted distractors: distinct values from `values` other than `exclude`."""
    out = []
    for v in values:
        s = fmt(v)
        if s != fmt(exclude) and s not in out:
            out.append(s)
    return out


# ---------------------------------------------------------------- investigation 1: mixture ratio
def _inv1(d):
    best, peak = d["best_isp_of"], d["peak_T_of"]
    v = d["valve_sweep"]
    lo, hi = v[0], v[-1]
    f = lambda x: f"O/F ≈ {x:.2f}"
    ofs = [r["of"] for r in d["map"]]
    qs = [
        _q("inv1-major", "Compare the two charts. What is the **major finding**?",
           "The best Isp comes from a fuel-rich mixture, not from the hottest flame",
           ["The best Isp comes from the hottest flame",
            "Isp keeps rising the more oxygen you add",
            "Mixture ratio changes the flame temperature but not Isp"],
           f"On the left chart Isp peaks at O/F ≈ {best:.2f} while flame temperature peaks at O/F ≈ {peak:.2f}. "
           "Exhaust speed scales with √(T/M): fuel-rich exhaust is slightly cooler but much lighter.", major=True),
        _q("inv1-best", "Left chart: at about what mixture ratio is Isp highest?",
           f(best), [f(peak), f(ofs[0]), f(ofs[-1])],
           f"The blue Isp curve tops out at O/F ≈ {best:.2f} ({d['best_isp']:.1f} s)."),
        _q("inv1-wall", "Right chart: what happens to the hottest wall temperature as the LOX valve opens "
                        f"from {lo['ox_valve_pct']}% to {hi['ox_valve_pct']}%?",
           f"It rises, from about {lo['Twg_max']:.0f} K to {hi['Twg_max']:.0f} K",
           [f"It falls, from about {hi['Twg_max']:.0f} K to {lo['Twg_max']:.0f} K",
            "It stays about the same", "It rises, then falls back"],
           "More oxygen moves the mixture toward the hottest flame and raises chamber pressure: both heat the wall."),
    ]
    if hi["ox_valve_pct"] == 100 and max(v, key=lambda r: r["isp"]) is hi and max(r["of"] for r in v) < best:
        qs.append(_q("inv1-reach", "The right chart's Isp is still rising at 100% open. Why can't the engine reach "
                                   "the best Isp from the left chart?",
                     f"Fully open, the LOX valve only reaches O/F {hi['of']:.2f}, short of the best O/F {best:.2f}",
                     ["The valve sweep uses a different propellant",
                      "Opening the valve lowers O/F",
                      "The best Isp only exists in vacuum"],
                     "With these pump pressures the valves alone cannot push enough oxygen: you would need more LOX "
                     "pump pressure or a smaller fuel-valve opening."))
    return qs


# ---------------------------------------------------------------- investigation 2: cooling vs bare wall
def _inv2(rows):
    props = list(dict.fromkeys(r["propellant"] for r in rows))
    regen = {r["propellant"]: r for r in rows if r["cooling"] == "regen"}
    bare = {r["propellant"]: r for r in rows if r["cooling"] == "none"}
    hottest = max(props, key=lambda p: regen[p]["Twg_max"])
    disp = lambda p: p.split(" (")[0]
    ch4 = next(p for p in props if "Methane" in p)
    t_bare = bare[ch4]["Twg_max"]
    dI = max(abs(regen[p]["isp"] - bare[p]["isp"]) for p in props)
    return [
        _q("inv2-major", "Compare regenerative cooling with the bare wall. What is the **major finding**?",
           "The jacket keeps the wall hundreds of kelvin cooler while Isp changes by only a few seconds",
           ["The jacket raises Isp by about 50 s",
            "The bare wall survives because its temperature stays under the limit",
            "Cooling wastes the heat, so the jacket lowers Isp a lot"],
           f"Bare walls reach ~{min(r['Twg_max'] for r in bare.values()):.0f}–{max(r['Twg_max'] for r in bare.values()):.0f} K "
           f"(far over the 800 K limit); with the jacket they drop to ~{min(r['Twg_max'] for r in regen.values()):.0f}–"
           f"{max(r['Twg_max'] for r in regen.values()):.0f} K, and Isp moves by at most {dI:.1f} s.", major=True),
        _q("inv2-hottest", "With regenerative cooling ON, which propellant still has the hottest wall?",
           disp(hottest), [disp(p) for p in props if p != hottest] + ["They are all the same"],
           f"{disp(hottest)}: {regen[hottest]['Twg_max']:.0f} K. Kerosene has a low heat capacity and flows slowly "
           "in the channels, so it carries heat away worst."),
        _q("inv2-heat", "Where does the heat that the jacket removes from the wall end up?",
           "Back in the combustion chamber, carried in by the heated fuel",
           ["Radiated away to the atmosphere", "In the liquid oxygen", "It is lost: that is why cooling costs Isp"],
           "The fuel picks the heat up in the channels and brings it to the injector, so regenerative cooling "
           "recycles energy. Its real cost is pressure drop."),
        _q("inv2-bare", "Bare-wall methane engine: roughly how hot does the wall get?",
           f"About {round(t_bare, -2):.0f} K",
           [f"About {round(t_bare / 2, -2):.0f} K", "About 800 K (right at the copper limit)",
            f"About {round(t_bare * 1.7, -3):.0f} K"],
           f"{t_bare:.0f} K: close to the gas recovery temperature, nearly four times the copper limit."),
    ]


# ---------------------------------------------------------------- investigation 3: channel design
def _inv3(d):
    cnt, hgt = d["count"], d["height"]
    best_n = min(cnt, key=lambda r: r["Twg_max"])
    best_h = min(hgt, key=lambda r: r["Twg_max"])
    fn = lambda r: f"{r['n_channels']} channels"
    fh = lambda r: f"{r['h_mm']:g} mm"

    def clearly_worse(rows, best):
        """Up to three distractors spread over the rows that are at least 20 K hotter than the best (fair choices)."""
        far = [r for r in rows if r["Twg_max"] >= best["Twg_max"] + 20.0]
        return [far[i] for i in sorted({0, len(far) // 2, len(far) - 1})] if far else []
    return [
        _q("inv3-major", "Look at how the wall temperature responds to channel count and height. What is the "
                         "**major finding**?",
           "Channel height has a clear optimum, and adding channels helps less and less until it levels off",
           ["Taller channels always make the wall cooler",
            "Channel geometry does not affect the wall temperature",
            "Fewer channels make the wall cooler"],
           f"Height: coolest at {best_h['h_mm']:g} mm ({best_h['Twg_max']:.0f} K); shorter and taller both run hotter. "
           f"Count: the wall falls from {cnt[0]['Twg_max']:.0f} K at {cnt[0]['n_channels']} channels and levels off "
           f"near {best_n['n_channels']} ({best_n['Twg_max']:.0f} K), just before the channels stop fitting around "
           "the throat.",
           major=True),
        _q("inv3-count", "Which channel count gives the coolest wall?",
           fn(best_n), _nearest_other(clearly_worse(cnt, best_n), best_n, fn)[:3],
           f"{best_n['n_channels']} channels: {best_n['Twg_max']:.0f} K. The curve is flat near the optimum: "
           "neighbouring counts are within a few kelvin."),
        _q("inv3-pump", f"Pump power goes DOWN with fewer channels ({cnt[0]['pump_kW']:.0f} kW at "
                        f"{cnt[0]['n_channels']} vs {cnt[-1]['pump_kW']:.0f} kW at {cnt[-1]['n_channels']}). Why?",
           "The pump pressure is fixed, so a bigger jacket pressure drop lets less fuel through",
           ["Fewer channels make the pumps more efficient",
            "Less heat reaches the fuel, so it is easier to pump",
            "The turbine supplies the missing power"],
           f"Jacket Δp rises from {cnt[-1]['dp_jacket_bar']:.1f} to {cnt[0]['dp_jacket_bar']:.1f} bar. The cost of fewer "
           "channels shows up as less fuel flow, chamber pressure and thrust, not as pump power."),
        _q("inv3-height", "Which channel height gives the coolest wall?",
           fh(best_h), _nearest_other(clearly_worse(hgt, best_h), best_h, fh)[:3],
           f"{best_h['h_mm']:g} mm. Very short channels choke the flow (huge Δp); very tall ones slow the coolant "
           "and their fins lose efficiency."),
    ]


# ---------------------------------------------------------------- investigation 4: expansion vs altitude
def _inv4(d):
    best = d["best"]
    eps_max = max(r["eps"] for r in d["rows"])
    sea = best["Sea level"]["eps"]
    alts = [a for a in best if best[a]["eps"] != eps_max]
    hi_alt = alts[-1]
    feps = lambda e: f"ε = {e:g}"
    sea_rows = [r for r in d["rows"] if r["alt"] == "Sea level"]
    worst = min(sea_rows, key=lambda r: r["isp"])
    return [
        _q("inv4-major", "Compare the Isp curves for each altitude. What is the **major finding**?",
           "The best expansion ratio grows with altitude: thinner air wants a bigger nozzle",
           ["One expansion ratio is best at every altitude",
            "The biggest nozzle is always best",
            "Altitude changes thrust but not Isp"],
           " · ".join(f"{a}: best ε = {b['eps']}" for a, b in best.items() if b["eps"] != eps_max)
           + f" · vacuum keeps rising up to ε = {eps_max}.", major=True),
        _q("inv4-sea", "What is the best expansion ratio at sea level?",
           feps(sea), [feps(best[hi_alt]["eps"]), feps(eps_max), feps(2)],
           f"ε = {sea}: there the exit pressure is closest to 1 atm."),
        _q("inv4-collapse", f"Why does sea-level Isp collapse at large ε (down to {worst['isp']:.0f} s at "
                            f"ε = {worst['eps']})?",
           "The nozzle is badly over-expanded: shocks form and the flow would separate",
           ["The throat stops choking", "The chamber pressure drops", "The propellant runs out"],
           "Exit pressure falls far below 1 atm, so the atmosphere pushes back on the exit (negative pressure "
           "thrust) and a shock moves inside the nozzle."),
        _q("inv4-vac", "In vacuum, what does Isp do as ε increases?",
           "Keeps rising: with no air outside, a bigger nozzle always helps",
           ["Peaks at ε = 6", "Falls", "Stays constant"],
           "With $p_a = 0$ there is no over-expansion. Real vacuum nozzles stop at a size and mass limit, not an "
           "Isp optimum."),
    ]


# ---------------------------------------------------------------- investigation 5: L* vs start-up
def _inv5(rows):
    ratios = [r["t90_ms"] / r["t90_theory_ms"] for r in rows]
    mean = sum(ratios) / len(ratios)
    r1 = next(r for r in rows if abs(r["L_star"] - 1.0) < 1e-9)
    r2 = next(r for r in rows if abs(r["L_star"] - 2.0) < 1e-9)
    fr = lambda x: f"About {x:.2f}×"
    return [
        _q("inv5-major", "Compare the simulated rise time with the first-order estimate. What is the **major "
                         "finding**?",
           "Start-up time is proportional to L*: a bigger chamber (per throat area) starts proportionally slower",
           ["Start-up time does not depend on L*",
            "Start-up time depends only on chamber pressure",
            "A bigger chamber starts faster"],
           f"The simulated rise time is {mean:.2f}× the estimate at every L*, so both are straight lines through "
           "the origin.", major=True),
        _q("inv5-double", f"L* goes from 1.0 m to 2.0 m. What happens to the rise time "
                          f"(simulated: {r1['t90_ms']:.2f} ms at 1.0 m)?",
           f"It roughly doubles, to about {r2['t90_ms']:.1f} ms",
           [f"It halves, to about {r1['t90_ms'] / 2:.1f} ms", "It stays the same",
            f"It quadruples, to about {4 * r1['t90_ms']:.1f} ms"],
           f"{r2['t90_ms']:.2f} ms: rise time ∝ L*."),
        _q("inv5-ratio", "How does the simulated rise time compare with the first-order estimate?",
           fr(mean), [fr(1.0), fr(1.5), fr(0.25)],
           f"{mean:.2f}× at every L*: the adiabatic chamber, starting cold at 1 atm, fills faster than the "
           "isothermal estimate assumes."),
        _q("inv5-short", "Why not just make L* tiny for the fastest start-up?",
           "The propellant needs residence time in the chamber to burn completely",
           ["The nozzle would unchoke", "The tanks would run dry", "Thrust would double"],
           "L* is a residence-time requirement: too short and droplets leave the chamber before they burn."),
    ]


BUILDERS = {"1": _inv1, "2": _inv2, "3": _inv3, "4": _inv4, "5": _inv5}


def questions(investigation_name: str, data) -> list:
    """Questions for an investigation (name as in core.investigations.INVESTIGATIONS, e.g. '1 · Mixture ratio')."""
    return BUILDERS[investigation_name[0]](data)


def max_points(qs) -> int:
    return sum(q.points for q in qs)
