"""
Mission Mode campaign: the storyline, difficulty tiers and unlock order around game/missions.py.

The story is fiction written for this class project. It is set at NASA, but the program, the
people and the events are invented; nothing here is affiliated with or endorsed by NASA.
No Streamlit imports: the app reads this module and keeps the player's progress in session state.
"""
from __future__ import annotations

from dataclasses import dataclass

DISCLAIMER = ("Fictional story for an AME 310 class project. The program, characters and events are invented and "
              "are not affiliated with or endorsed by NASA.")

PROGRAM = "Project Aurora"

INTRO = (
    "**Welcome to the propulsion branch.** You have just joined NASA's engine test complex as a junior propulsion "
    f"engineer on **{PROGRAM}**: a small methane engine meant to push a lunar cargo lander off the pad and up "
    "through the atmosphere. Your mentor, **Dr. Maya Chen**, runs the test stand. Flight Director **Sam Okafor** "
    "signs off on every firing. Each chapter is a real engineering problem the program hits on its way to flight. "
    "Solve it, and the next one unlocks."
)

CHARACTERS = {
    "chen": ("Dr. Maya Chen · Lead Propulsion Engineer", "👩🏽‍🔬"),
    "okafor": ("Sam Okafor · Flight Director", "🧑🏿‍✈️"),
    "reyes": ("Lt. Ana Reyes · Spacecraft Systems", "👩🏻‍🚀"),
    "patel": ("Dev Patel · Turbomachinery", "🧑🏾‍🔧"),
}


@dataclass(frozen=True)
class Tier:
    key: str
    name: str
    color: str      # badge colour (CSS)
    blurb: str


TIERS = [
    Tier("easy", "Easy", "#2e9d5b", "Learn the controls: one or two sliders decide the outcome."),
    Tier("hard", "Hard", "#2a6fdb", "Transients and chemistry: think before you slide."),
    Tier("extreme", "Extreme", "#e08a00", "Several limits at once; fixing one breaks another."),
    Tier("expert", "Expert", "#c0392b", "Coupled systems: the right answer needs two coordinated changes."),
    Tier("impossible", "Impossible", "#6c2bd9", "Everything at once. It is not actually impossible… probably."),
]
TIER_BY_KEY = {t.key: t for t in TIERS}


@dataclass(frozen=True)
class Level:
    mission: str        # key in game.missions.MISSIONS
    tier: str
    chapter: str
    speaker: str        # key in CHARACTERS
    briefing: str       # story before the attempt
    debrief: str        # story after a pass


LEVELS = [
    Level("booster", "easy", "Chapter 1 · First Fire", "chen",
          "First day on the stand, and Okafor wants a demo before lunch. We'll start simple: a hot-gas chamber and "
          "nozzle, kerosene exhaust, sea level. Give me a steady 15 kN without blowing past 60 bar in the chamber, "
          "and keep that nozzle flowing full. The test stand neighbours hate it when the plume shreds itself.",
          "Clean burn, nice shock-free plume. Okafor nodded, which for him is a standing ovation. Welcome aboard."),
    Level("rcs", "easy", "Chapter 2 · Station Keeping", "reyes",
          "Before any engine flies, the lander needs to point itself in space. Our attitude thrusters are plain "
          "nitrogen blowdown jets. In vacuum they need at least 6000 N·s of impulse from one tank: 60 litres "
          "max, rated 300 bar. Squeeze every newton-second out of that gas.",
          "That's enough impulse to hold attitude through the whole descent. I'll tell the guidance team they can "
          "stop worrying."),
    Level("startup", "hard", "Chapter 3 · Hard Start", "okafor",
          "We aborted this morning's test. The chamber took too long to come up to pressure, and a slow start "
          "is how engines blow up. I need 90% chamber pressure within 5 ms of the valves opening. And no "
          "cheating with a tiny chamber: Chen insists L* stays at least 1 m so the propellant actually burns.",
          "5 ms start-up, and L* still healthy. The abort review is closed. Good work, engineer."),
    Level("mixture", "hard", "Chapter 4 · Running Hot", "chen",
          "Now the real engine: liquid methane and LOX through pumps, valves and a regeneratively cooled chamber. "
          "The pumps are fixed for this test, and with both valves wide open it runs oxygen-rich: hot, wasteful, "
          "and cooking its own wall. Tune the mixture until Isp is within 1.5% of the best it can do.",
          "Right on the Isp peak, and the wall stopped glowing. Notice the best mixture is fuel-rich of the "
          "hottest flame: lighter exhaust beats hotter exhaust."),
    Level("cooling", "extreme", "Chapter 5 · Turn Up the Heat", "okafor",
          "The lander got heavier. Of course it did. We need 25 kN at sea level from the same engine. More "
          "chamber pressure means more heat into the wall, and the copper liner loses its strength above 800 K. Make the "
          "thrust without losing the engine, and don't waste pump power doing it.",
          "25 kN and a wall that survives. Procurement thanks you for not ordering a new chamber."),
    Level("climb", "extreme", "Chapter 6 · Climb-Out", "reyes",
          "The engine now fires all the way from the pad to 25 km. One fixed nozzle has to work in thick air at "
          "lift-off and near-vacuum at the top. Too big, and the flow tears off the wall at sea level. Too small, "
          "and you waste Isp up high. Find the sweet spot.",
          "The plume went over-expanded, ideal, then under-expanded, exactly as the textbook says. Average Isp "
          "on target. That nozzle is going on the flight article."),
    Level("expander", "expert", "Chapter 7 · Close the Loop", "patel",
          "Management cut the gas generator: too heavy, and it throws propellant overboard. The pumps now have to "
          "run on a turbine spun by methane we heat in the cooling jacket. That's an expander cycle. The catch is "
          "that the turbine wants hot fuel, but methane breaks down above 500 K. Make the turbine carry the pumps "
          "for the whole burn.",
          "Turbine power ≥ pump power, every millisecond. The loop is closed. You just designed a closed-cycle "
          "engine."),
    Level("kerosene", "expert", "Chapter 8 · Kerosene Under Fire", "chen",
          "Contingency planning: if the methane supply slips, the backup engine burns kerosene. I fired it "
          "yesterday and the copper hit 1100 K. Kerosene is a terrible coolant, and it cokes above 560 K. Film "
          "cooling will help, but film fuel doesn't burn, and we can't give up much Isp.",
          "Film plus a thinner liner. Two fixes, each too weak alone. That's real engineering. The backup "
          "engine is certified."),
    Level("spare_parts", "expert", "Chapter 9 · Spare Parts", "patel",
          "Bad news from the supply chain: the flight engine's parts are on back-order, and Okafor still wants the "
          "backup booster on the stand this week. No machining, no new sliders. We build it from what's on the "
          "shelf: four nozzles, four liners, three turbopumps, four valve kits. It has to climb from the pad to "
          "20 km on a turbine-driven pump set. Drag one part into each slot and make every number green.",
          "Every part off the shelf, and every number green. Notice that each wrong part failed a different "
          "objective: that's how you diagnose an engine. Read the failure, find the part that owns it."),
    Level("impossible", "impossible", "Chapter 10 · The Impossible Engine", "okafor",
          "This is it: the flight engine. Gas-generator cycle, lift-off from the pad, 4 seconds to 30 km. It "
          "needs 26 kN at lift-off and 302 s of system Isp, counting every kilogram the gas generator dumps. No "
          "separation, every limit respected. The review board called it impossible. Prove them wrong.",
          f"{PROGRAM} is go for flight. Every number on the board is green. Chen is framing your test report. "
          "Congratulations, engineer. You did the impossible."),
]
LEVEL_BY_MISSION = {lv.mission: lv for lv in LEVELS}


def unlocked(cleared: set, index: int, free_play: bool = False) -> bool:
    """Level `index` unlocks once every earlier level has been cleared (or in instructor free-play)."""
    return free_play or all(lv.mission in cleared for lv in LEVELS[:index])


def rank(total_score: float, n_cleared: int) -> str:
    """Career title shown in the sidebar."""
    if n_cleared == len(LEVELS):
        return "Chief Engineer 🏆"
    titles = ["Intern", "Junior Engineer", "Propulsion Engineer", "Senior Engineer", "Lead Engineer"]
    return titles[min(n_cleared // 2, len(titles) - 1)]
