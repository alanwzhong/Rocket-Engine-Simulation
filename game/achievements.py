"""
Achievements: badges for things you do in the lab.

Two kinds:
  * RUN achievements are checked on every simulation result, whether it came from Free Play or from a
    Mission Mode attempt (so most can be earned either way).
  * PROGRESS achievements are checked on the player's progress: chapters cleared, first-try clears,
    quiz answers, saved runs, number of simulations.

Every check uses the simulation's own numbers (engineering criteria, not arbitrary points).
No Streamlit imports: the app stores what has been unlocked in session state.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from .campaign import LEVELS, TIERS

FREE, MISSIONS, QUIZ, LAB = "Engineering feats", "Mission Mode", "Investigations", "Lab life"
CATEGORIES = [FREE, MISSIONS, QUIZ, LAB]


@dataclass(frozen=True)
class Achievement:
    key: str
    icon: str
    title: str
    description: str          # what you did (shown once unlocked)
    hint: str                 # how to get it (shown while locked)
    category: str
    check: Callable | None = None   # RUN achievements: check(facts) -> bool


# ---------------------------------------------------------------- facts about one run
def run_facts(res):
    """Numbers the run achievements look at, computed once per result."""
    c = res.config
    full = getattr(res, "kind", "") == "full"
    fed = res.mdot_in > 1e-6
    if full:
        k = res.steady_index()
        burn = res.full_burn() & (res.mdot_out > 0) & fed
    else:
        idx = np.where((res.t >= c.valve_open_time) & (res.t < c.valve_close_time))[0]
        k = int(idx[-1]) if idx.size else int(np.argmax(res.thrust))
        burn = (res.t >= c.valve_open_time) & (res.t < c.valve_close_time) & (res.mdot_out > 0) & fed
    if not burn.any() and bool(fed.any()):
        burn = (res.mdot_out > 0) & fed
    regimes = [res.regime[i] for i in np.where(burn)[0]]
    p_ss = float(res.p_c[k])
    hit = np.where((res.t >= c.valve_open_time) & (res.p_c >= 0.9 * p_ss))[0] if p_ss > 2e5 else np.array([])
    f = dict(
        full=full, cfg=c, k=k,
        flowing=bool(burn.any()),
        thrust_max=float(res.thrust.max()), thrust_k=float(res.thrust[k]), isp_k=float(res.isp[k]),
        Me_max=float(res.Me[burn].max()) if burn.any() else 0.0,
        regimes=regimes, pa_k=float(res.pa[k]), warnings=list(res.warnings),
        rise=float(res.t[hit[0]] - c.valve_open_time) if hit.size else None,
        impulse=float(res.total_impulse),
    )
    if full:
        gg = res.mdot_gg[burn]
        f.update(wall_max=float(res.T_wg_max[burn].max()) if burn.any() else 0.0,
                 wall_limit=c.jacket.T_wall_limit, cycle=c.turbopump.cycle, propellant=c.propellant.name,
                 margin_min=float(np.min(c.turbopump.mechanical_efficiency * res.turbine_power[burn]
                                         - res.pump_power[burn])) if burn.any() else -1.0,
                 gg_worked=bool(gg.size and np.isfinite(gg).all() and np.any(gg > 0)))
    return f


def _cool_and_strong(f):
    return f["full"] and f["thrust_k"] >= 20e3 and f["wall_max"] <= 700.0


# ---------------------------------------------------------------- the list
ACHIEVEMENTS = [
    # ---- engineering feats (any run: Free Play or Mission Mode)
    Achievement("first_light", "🔥", "First Light", "Ran your first engine simulation.",
                "Run any simulation.", FREE, lambda f: f["flowing"]),
    Achievement("supersonic", "🌀", "Mach 3", "Exhaust left the nozzle faster than Mach 3.",
                "Make the exit Mach number reach 3 (big expansion ratio).", FREE, lambda f: f["Me_max"] >= 3.0),
    Achievement("perfect_expansion", "🎯", "Perfectly Expanded",
                "The nozzle hit pₑ = pₐ during the burn: the textbook ideal.",
                "Match the nozzle exit pressure to the outside pressure.", FREE,
                lambda f: any(r.startswith("Ideally") for r in f["regimes"])),
    Achievement("shock_inside", "💥", "Shock to the System", "Put a normal shock inside your nozzle.",
                "Over-expand a nozzle badly at sea level.", FREE,
                lambda f: any(r.startswith("Normal shock") for r in f["regimes"])),
    Achievement("vacuum", "🌌", "Vacuum Specialist", "Reached 300 s of Isp in vacuum.",
                "Fire in vacuum with Isp of at least 300 s.", FREE,
                lambda f: f["pa_k"] == 0.0 and f["isp_k"] >= 300.0),
    Achievement("heavy_lifter", "🏋️", "Heavy Lifter", "Made 50 kN of thrust.",
                "Reach 50 kN of thrust.", FREE, lambda f: f["thrust_max"] >= 50e3),
    Achievement("lightning_start", "⚡", "Lightning Start", "Chamber reached 90% pressure within 5 ms.",
                "Get the chamber to 90% of its steady pressure within 5 ms of the valves opening.", FREE,
                lambda f: f["rise"] is not None and f["rise"] <= 0.005),
    Achievement("hydrogen", "💧", "Hydrogen Power", "LOX/hydrogen engine at 340 s of Isp or better.",
                "Get 340 s of Isp from the full LOX/hydrogen engine.", FREE,
                lambda f: f["full"] and "Hydrogen" in f["propellant"] and f["isp_k"] >= 340.0),
    Achievement("cool_head", "❄️", "Cool Under Pressure", "20 kN of thrust with the wall under 700 K.",
                "Full engine: at least 20 kN with the hottest wall at 700 K or less.", FREE, _cool_and_strong),
    Achievement("meltdown", "🫠", "Meltdown", "Ran a bare wall past 2500 K. The engine would not survive.",
                "Switch the cooling off and watch the wall temperature.", FREE,
                lambda f: f["full"] and f["cfg"].cooling == "none" and f["wall_max"] >= 2500.0),
    Achievement("film_star", "🎬", "Film Star", "Used at least 10% film cooling with the wall under its limit.",
                "Use ≥ 10% film cooling and keep the wall under its limit.", FREE,
                lambda f: f["full"] and f["flowing"] and f["cfg"].film_fraction >= 0.10
                and f["wall_max"] <= f["wall_limit"]),
    Achievement("turbine", "⚙️", "Spin It Up", "Drove the pumps with a gas-generator turbine.",
                "Run the full engine with a gas-generator power cycle.", FREE,
                lambda f: f["full"] and f["cycle"] == "gas_generator" and f["gg_worked"]),
    Achievement("closed_loop", "🔁", "Closed Loop", "Expander turbine carried the pumps for the whole burn.",
                "Close the power balance with the expander cycle.", FREE,
                lambda f: f["full"] and f["flowing"] and f["cycle"] == "expander" and f["margin_min"] >= 0.0
                and not any("not possible" in w for w in f["warnings"])),
    Achievement("high_flyer", "🚀", "High Flyer", "Fired the engine on a climb to 25 km or higher.",
                "Run a climb that ends at 25 km or above.", FREE,
                lambda f: f["flowing"] and bool(getattr(f["cfg"], "climb", None)) and f["cfg"].climb[1] >= 25_000.0),
    Achievement("throttle", "🎚️", "Throttle Jockey", "Throttled the engine mid-burn.",
                "Use the mid-burn valve event (Full Engine, Valves tab).", FREE,
                lambda f: f["full"] and f["flowing"] and f["cfg"].throttle_time is not None
                and f["cfg"].throttle_level < 1.0 - 1e-12),
    Achievement("empty", "⛽", "Running on Empty", "Ran a propellant tank dry.",
                "Burn longer than your tanks can supply.", FREE,
                lambda f: any("ran dry" in w for w in f["warnings"])),
    Achievement("cold_gas", "🧊", "Cold Gas Hero", "Got 5000 N·s from a cold-gas blowdown thruster.",
                "Basic Lab, blowdown tank: reach 5000 N·s of total impulse.", FREE,
                lambda f: not f["full"] and f["cfg"].feed_mode == "blowdown" and f["impulse"] >= 5000.0),
    # ---- Mission Mode progress
    *[Achievement("tier_" + t.key, ["🥉", "🥈", "🥇", "🎖️", "👑"][i], f"{t.name} Cleared",
                  f"Cleared every {t.name} chapter.", f"Clear every {t.name} chapter in Mission Mode.", MISSIONS)
      for i, t in enumerate(TIERS)],
    Achievement("first_try", "✨", "Nailed It", "Cleared a chapter on the first attempt.",
                "Pass a mission on your first try.", MISSIONS),
    Achievement("perfectionist", "💯", "Perfectionist", "Scored 99 or more on a mission.",
                "Score at least 99 / 100 on any mission.", MISSIONS),
    Achievement("chief", "🏆", "Chief Engineer", "Cleared the whole campaign.",
                "Clear all ten chapters.", MISSIONS),
    # ---- Investigations Lab quizzes
    Achievement("quiz_first", "✏️", "First Answer", "Answered your first quiz question correctly.",
                "Answer any Investigations quiz question correctly.", QUIZ),
    Achievement("quiz_one", "🔬", "Investigator", "Answered every question in one investigation correctly.",
                "Get a perfect score on one investigation's quiz.", QUIZ),
    Achievement("quiz_major", "🔍", "Sharp Eye", "Named the major finding of all five investigations.",
                "Get all five ⭐ major-finding questions right.", QUIZ),
    Achievement("quiz_all", "🎓", "Top of the Class", "Perfect score on every investigation quiz.",
                "Answer every quiz question correctly.", QUIZ),
    # ---- lab life
    Achievement("lab_rat", "🐁", "Lab Rat", "Ran 10 simulations.", "Run 10 simulations (any mode).", LAB),
    Achievement("comparison", "⚖️", "Side by Side", "Saved three runs for comparison.",
                "Save three runs with 💾 Save for comparison.", LAB),
]
BY_KEY = {a.key: a for a in ACHIEVEMENTS}


def check_run(res) -> list:
    """Keys of the RUN achievements this result earns."""
    f = run_facts(res)
    out = []
    for a in ACHIEVEMENTS:
        if a.check is None:
            continue
        try:
            if a.check(f):
                out.append(a.key)
        except (KeyError, AttributeError, TypeError, ValueError):
            pass                     # a check that does not apply to this kind of run
    return out


def check_progress(cleared: dict, first_try: set, quiz_answers: dict, questions: dict, n_saved: int,
                   n_runs: int) -> list:
    """
    Keys of the PROGRESS achievements earned so far.
    cleared: mission key -> best score · first_try: missions cleared on attempt 1 ·
    quiz_answers: question id -> chosen option · questions: investigation name -> list of quiz.Question.
    """
    out = []
    for t in TIERS:
        keys = [lv.mission for lv in LEVELS if lv.tier == t.key]
        if keys and all(k in cleared for k in keys):
            out.append("tier_" + t.key)
    if first_try:
        out.append("first_try")
    if any(v >= 99.0 for v in cleared.values()):
        out.append("perfectionist")
    if len(cleared) == len(LEVELS):
        out.append("chief")
    right = lambda q: quiz_answers.get(q.qid) == q.answer
    all_q = [q for qs in questions.values() for q in qs]
    if any(right(q) for q in all_q):
        out.append("quiz_first")
    if any(qs and all(right(q) for q in qs) for qs in questions.values()):
        out.append("quiz_one")
    majors = [q for q in all_q if q.major]
    if majors and all(right(q) for q in majors):
        out.append("quiz_major")
    if all_q and all(right(q) for q in all_q):
        out.append("quiz_all")
    if n_runs >= 10:
        out.append("lab_rat")
    if n_saved >= 3:
        out.append("comparison")
    return out
