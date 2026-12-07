"""
Flight Missions: an optional track after the Project Aurora campaign. Three missions fly the educational
flight model (core.flight) instead of the engine model:

  * Reach Low Earth Orbit       -- the orbit the flight model computes must stay up and stay low;
  * Reach Geostationary Orbit   -- near-circular, equatorial, and a period that matches Earth's rotation;
  * Deliver a Payload           -- reach a target orbit AND release the payload there.

Each mission reuses the campaign's Objective / MissionResult pattern (game.missions), and every objective says
why it passed or failed. The SAME FlightResult feeds the checklist, the score and the Launch Replay.
Progress is kept separately from the campaign (the app stores it under its own key), so the campaign's
chapters, score and achievements are unchanged. No Streamlit imports.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

from core.flight import (SIDEREAL_DAY, FlightPlan, Stage, Vehicle, simulate_flight)
from game.missions import MissionResult, Objective

TRACK = "Flight Missions"

# fictional launchers (round numbers, roughly a small and a medium two-stage kerosene/LOX launcher)
SMALL = (Stage("Stage 1", 110e3, 8e3, 2.3e6, 311.0, 282.0), Stage("Stage 2", 20e3, 1.8e3, 200e3, 345.0, 345.0))
MEDIUM = (Stage("Stage 1", 200e3, 14e3, 4.2e6, 311.0, 282.0), Stage("Stage 2", 40e3, 3.2e3, 350e3, 345.0, 345.0))
KICK = Stage("Kick stage", 4500.0, 500.0, 0.0, 320.0, 320.0)

CAPE = "Cape Canaveral (28.5° N)"
SITES = {"Equator (0°)": 0.0, "Kourou (5.2° N)": 5.2, CAPE: 28.5}

LEO_PERIGEE_MIN, LEO_APOGEE_MAX = 180.0, 2000.0
GEO_E_MAX, GEO_PERIOD_TOL, GEO_INC_MAX = 0.01, 0.005, 1.0
DELIVERY_LO, DELIVERY_HI, DELIVERY_E_MAX = 550.0, 650.0, 0.01

ASSUMPTIONS = [
    "Planar point-mass flight in the orbital plane around a spherical Earth with inverse-square gravity.",
    "Scripted guidance, not an optimiser: vertical rise, your pitch-over, a gravity turn, then stage 2 holds "
    "altitude while it builds speed into a ~200 km parking orbit.",
    "Drag from an exponential atmosphere (1.225 kg/m³ at sea level, 8.5 km scale height); stage 1's Isp falls "
    "with outside pressure.",
    "Coasts follow exact Kepler orbits. Circularisation, orbit raises, transfer and plane-change burns are "
    "INSTANTANEOUS (impulsive); their propellant comes from the rocket equation, so a stage can run short.",
    "The launch latitude sets the starting inclination of a due-east launch; inclination is tracked as a number "
    "and only an apogee plane-change burn reduces it.",
    "The launchers are fictional, with round-number masses, thrusts and Isp.",
]


@dataclass(frozen=True)
class Choice:
    key: str
    label: str
    kind: str                      # "slider" or "select"
    default: object
    lo: float = 0.0
    hi: float = 1.0
    step: float = 1.0
    options: tuple = ()
    help: str = ""


@dataclass
class FlightMission:
    key: str
    title: str
    speaker: str                   # game.campaign.CHARACTERS key
    briefing: str
    debrief: str
    goals: list
    choices: list
    vehicle: Callable              # choices -> Vehicle
    plan: Callable                 # choices -> FlightPlan
    evaluate: Callable             # (FlightResult, choices) -> MissionResult
    solution: dict                 # a known passing set of choices (used by the tests)
    failing: dict                  # a known failing set of choices (used by the tests)
    what_if: Callable              # choices -> (description, other choices): one choice changed
    fixed: dict = field(default_factory=dict)   # shown to the student: what the mission sets


def _obj(name, target, actual, ok, why_ok, why_bad):
    return Objective(name, target, actual, bool(ok), why_ok if ok else why_bad)


def _km(v):
    return "—" if v is None or not math.isfinite(v) else f"{v:,.0f} km"


def _perigee(km):
    return "Sub-orbital · falls back to Earth" if km is not None and km < 0 else _km(km)


def _finish(objs, score, text, tips):
    passed = all(o.ok for o in objs)
    return MissionResult(passed, min(max(float(score), 0.0), 100.0) if passed else 0.0, objs, text,
                         [] if passed else tips)


# ---------------------------------------------------------------- 1. low Earth orbit
def _eval_leo(fr, ch):
    o = fr.orbit
    peri, apo = o["perigee_km"], o["apogee_km"]
    objs = [
        _obj("Orbit reached (perigee above the atmosphere)", f"perigee ≥ {LEO_PERIGEE_MIN:.0f} km", _perigee(peri),
             o["bound"] and peri >= LEO_PERIGEE_MIN and not fr.crashed,
             "The lowest point clears the dense atmosphere, so the orbit lasts.",
             "The lowest point is in (or below) the atmosphere: the vehicle comes back down."
             if not fr.crashed else "The flight never reached orbital speed and fell back."),
        _obj("Low Earth orbit (not too high)", f"apogee ≤ {LEO_APOGEE_MAX:,.0f} km", _km(apo),
             o["bound"] and apo <= LEO_APOGEE_MAX,
             "The highest point is within the altitude cap.",
             "The flight has no bound apogee within the altitude cap."),
        _obj("Near-circular", "eccentricity ≤ 0.05", f"{o['e']:.3f}", o["e"] <= 0.05,
             "Perigee and apogee are close: a near-circular orbit.",
             "Perigee and apogee differ a lot: the circularisation burn ran short or never happened."),
    ]
    score = 60 + 40 * min(1.0, fr.dv_left / 800.0)
    return _finish(objs, score,
                   f"60 for reaching orbit + 40 × propellant margin ({fr.dv_left:.0f} m/s of 800 m/s left)",
                   ["Too small a pitch-over climbs almost vertically: lots of height, too little sideways speed. "
                    "Too large a pitch-over turns over in the thick air and comes back down.",
                    "Orbit is about going sideways fast (~7.7 km/s), not going up."])


# ---------------------------------------------------------------- 2. geostationary orbit
def _eval_geo(fr, ch):
    o = fr.orbit
    period, e, inc = o["period"], o["e"], o["inclination_deg"]
    err = abs(period - SIDEREAL_DAY) / SIDEREAL_DAY if math.isfinite(period) else math.inf
    objs = [
        _obj("Near-circular", f"eccentricity ≤ {GEO_E_MAX}", f"{e:.4f}", o["bound"] and e <= GEO_E_MAX,
             "Circular: the satellite keeps the same speed and height all day.",
             "Elliptical: it would drift back and forth across the sky every day (the apogee burn ran short?)."),
        _obj("Period matches Earth's rotation",
             f"{SIDEREAL_DAY:,.0f} s ± {100 * GEO_PERIOD_TOL:.1f}% (one sidereal day)",
             f"{period:,.0f} s" if math.isfinite(period) else "not in orbit", err <= GEO_PERIOD_TOL,
             "One orbit per sidereal day: the satellite keeps pace with the ground below.",
             "The period differs from one sidereal day, so the satellite drifts east or west: the orbit radius "
             f"must be {42164:,} km (altitude 35,786 km)."),
        _obj("Equatorial", f"inclination ≤ {GEO_INC_MAX:.0f}°", f"{inc:.2f}°", inc <= GEO_INC_MAX,
             "In the equator's plane, so it does not swing north and south.",
             "Inclined: it would trace a figure-eight north and south every day. Launch nearer the equator, or "
             "remove the inclination with a plane change at apogee."),
    ]
    score = 70 + 30 * min(1.0, fr.dv_left / 300.0)
    return _finish(objs, score, f"70 for a geostationary orbit + 30 × kick-stage margin ({fr.dv_left:.0f} m/s of "
                                "300 m/s left)",
                   ["A Hohmann transfer to the geostationary radius (altitude 35,786 km) gives the right period.",
                    "A plane change is cheapest at apogee, where the satellite moves slowest, but it still costs "
                    "propellant: the farther from the equator you launch, the more it costs."])


# ---------------------------------------------------------------- 3. payload delivery
def _eval_delivery(fr, ch):
    ro = fr.release_orbit
    orbit = fr.orbit if ro is None else ro
    peri, apo, e = orbit["perigee_km"], orbit["apogee_km"], orbit["e"]
    reached = orbit["bound"] and peri > 0 and (ro is not None or not fr.crashed)
    orbit_obj = _obj("Orbit reached", "bound orbit with perigee above the surface",
                     _perigee(peri) if orbit["bound"] else "No bound orbit", reached,
                     "The trajectory closes around Earth above the surface.",
                     "The launch fell back before reaching orbit." if fr.crashed else
                     "This trajectory does not close around Earth above the surface.")
    if ro is None:
        why = ("The flight never reached orbit, so the planned release could not take place." if not reached else
               "The flight reached orbit, but there was no release event.")
        tip = ("Review the ascent replay and adjust the flight plan to reach orbit." if not reached else
               "Choose a release point after reaching the target orbit.")
        objs = [Objective("Payload released", "a release event", "No release", False, why), orbit_obj]
        return _finish(objs, 0, "60 for delivery + 40 × stage-2 margin", [tip])
    objs = [
        _obj("Payload released", "a release event", f"released at t = {fr.release_t:,.0f} s", True,
             "The payload separated from the stage.", ""),
        orbit_obj,
        _obj("Released in the target band", f"{DELIVERY_LO:.0f}–{DELIVERY_HI:.0f} km (perigee and apogee)",
             _perigee(peri) if peri < 0 else f"{_km(peri)} × {_km(apo)}",
             ro["bound"] and peri >= DELIVERY_LO and apo <= DELIVERY_HI,
             "The whole orbit the payload was left on lies in the customer's band.",
             "At release the payload's orbit leaves the band: it was released too early (before the raise and "
             "circularisation) or the target altitude is outside the band."),
        _obj("Released into a circular orbit", f"eccentricity ≤ {DELIVERY_E_MAX}", f"{e:.4f}", e <= DELIVERY_E_MAX,
             "Circular at release: the payload stays where the customer wants it.",
             "Elliptical at release: the payload keeps the orbit it was dropped on, low point and all."),
    ]
    score = 60 + 40 * min(1.0, fr.dv_left / 600.0)
    return _finish(objs, score, f"60 for delivery + 40 × stage-2 margin ({fr.dv_left:.0f} m/s of 600 m/s left)",
                   ["A payload keeps the orbit it is released on: release only after the final circularisation.",
                    "Set the target altitude inside the customer's band."])


def _leo_vehicle(ch):
    return Vehicle(SMALL, 3000.0)


def _geo_what_if(choices):
    site = "Kourou (5.2° N)" if choices["site"] == CAPE else CAPE
    return f"launch from {site}", dict(choices, site=site)


MISSIONS = {
    "leo": FlightMission(
        "leo", "Reach Low Earth Orbit", "okafor",
        "Aurora's cargo lander rides to orbit on a small two-stage launcher. Okafor wants proof that our ascent "
        "plan works before anything flies: put a 3-tonne test mass into a low, near-circular orbit. You choose "
        "how hard the vehicle pitches over after the vertical rise, and the orbit altitude.",
        "Perigee and apogee both clear the atmosphere. Okafor: \"That's an orbit, not a very long jump.\"",
        [f"Perigee ≥ {LEO_PERIGEE_MIN:.0f} km (above the atmosphere)", f"Apogee ≤ {LEO_APOGEE_MAX:,.0f} km",
         "Eccentricity ≤ 0.05"],
        [Choice("pitch", "Pitch-over angle after the vertical rise (deg)", "slider", 4.0, 1.0, 20.0, 0.5,
                help="How far the vehicle tips toward the east at 10 s. The gravity turn does the rest."),
         Choice("alt", "Target orbit altitude (km)", "slider", 300.0, 200.0, 1000.0, 10.0)],
        _leo_vehicle,
        lambda ch: FlightPlan(pitch_kick_deg=ch["pitch"], target_apoapsis_km=ch["alt"], latitude_deg=28.5),
        _eval_leo, solution={"pitch": 10.0, "alt": 300.0}, failing={"pitch": 4.0, "alt": 300.0},
        what_if=lambda ch: ((f"pitch-over {4.0 if ch['pitch'] >= 7 else 10.0:g}° instead of {ch['pitch']:g}°"),
                            dict(ch, pitch=4.0 if ch["pitch"] >= 7 else 10.0)),
        fixed={"Vehicle": "small two-stage launcher", "Payload": "3,000 kg", "Launch site": CAPE}),
    "geo": FlightMission(
        "geo", "Reach Geostationary Orbit", "reyes",
        "A relay satellite for the lunar program must hover over one spot on the equator: a geostationary orbit. "
        "The medium launcher drops it in a 250 km parking orbit; a kick stage with 4.5 t of propellant does the "
        "rest. Pick the launch site, the transfer orbit's apogee, and how much inclination to remove there.",
        "Circular, equatorial, one orbit per sidereal day. Reyes: \"It's parked. The dish on the pad never has "
        "to move again.\"",
        [f"Eccentricity ≤ {GEO_E_MAX}", f"Period within {100 * GEO_PERIOD_TOL:.1f}% of one sidereal day "
         f"({SIDEREAL_DAY:,.0f} s)", f"Inclination ≤ {GEO_INC_MAX:.0f}°"],
        [Choice("site", "Launch site", "select", "Cape Canaveral (28.5° N)", options=tuple(SITES),
                help="A due-east launch starts with an inclination equal to the site's latitude."),
         Choice("apogee", "Transfer orbit apogee altitude (km)", "slider", 30000.0, 20000.0, 40000.0, 1.0),
         Choice("plane", "Plane change at apogee (deg)", "slider", 0.0, 0.0, 30.0, 0.1)],
        lambda ch: Vehicle(MEDIUM, 1200.0, kick=KICK),
        lambda ch: FlightPlan(pitch_kick_deg=10.0, target_apoapsis_km=250.0, latitude_deg=SITES[ch["site"]],
                              transfer_apogee_km=ch["apogee"], plane_change_deg=ch["plane"]),
        _eval_geo, solution={"site": "Kourou (5.2° N)", "apogee": 35786.0, "plane": 5.2},
        failing={"site": "Cape Canaveral (28.5° N)", "apogee": 35786.0, "plane": 28.5},
        what_if=_geo_what_if,
        fixed={"Vehicle": "medium two-stage launcher + kick stage", "Satellite": "1,200 kg",
               "Kick stage": "4,500 kg propellant, Isp 320 s", "Parking orbit": "250 km"}),
    "delivery": FlightMission(
        "delivery", "Deliver a Payload", "chen",
        "A paying customer: a 2.5-tonne science satellite that must be released into a circular orbit between "
        "550 and 650 km. The stage carries it there, but the payload only counts as delivered once it is "
        "released, and it keeps whatever orbit it is released on.",
        "Released into a clean circular orbit inside the band. The customer's ground station has it on the first "
        "pass. Chen: \"Invoice them.\"",
        ["An orbit that clears Earth's surface", "A release event",
         f"Orbit at release within {DELIVERY_LO:.0f}–{DELIVERY_HI:.0f} km",
         f"Eccentricity at release ≤ {DELIVERY_E_MAX}"],
        [Choice("pitch", "Pitch-over angle after the vertical rise (deg)", "slider", 10.0, 1.0, 20.0, 0.5),
         Choice("alt", "Target orbit altitude (km)", "slider", 400.0, 200.0, 1000.0, 10.0),
         Choice("release", "Release the payload", "select", "At stage-2 cutoff",
                options=("At stage-2 cutoff", "After reaching the target orbit", "Do not release"))],
        lambda ch: Vehicle(SMALL, 2500.0),
        lambda ch: FlightPlan(pitch_kick_deg=ch["pitch"], target_apoapsis_km=ch["alt"], latitude_deg=28.5,
                              release={"At stage-2 cutoff": "cutoff", "After reaching the target orbit": "orbit",
                                       "Do not release": "none"}[ch["release"]]),
        _eval_delivery, solution={"pitch": 10.0, "alt": 600.0, "release": "After reaching the target orbit"},
        failing={"pitch": 10.0, "alt": 600.0, "release": "At stage-2 cutoff"},
        what_if=lambda ch: (("release at stage-2 cutoff" if ch["release"] != "At stage-2 cutoff"
                             else "release after reaching the target orbit"),
                            dict(ch, release="At stage-2 cutoff" if ch["release"] != "At stage-2 cutoff"
                                 else "After reaching the target orbit")),
        fixed={"Vehicle": "small two-stage launcher", "Payload": "2,500 kg", "Launch site": CAPE}),
}


def defaults(key: str) -> dict:
    return {c.key: c.default for c in MISSIONS[key].choices}


def fly(key: str, choices: dict | None = None):
    """(FlightResult, MissionResult) for a mission with the student's choices (no Streamlit)."""
    m = MISSIONS[key]
    ch = dict(defaults(key), **(choices or {}))
    fr = simulate_flight(m.vehicle(ch), m.plan(ch))
    return fr, m.evaluate(fr, ch)


def summary(fr) -> dict:
    """The few numbers shown when comparing a choice with its alternative."""
    o = fr.orbit
    return {"Perigee": _perigee(o["perigee_km"]), "Apogee": _km(o["apogee_km"]), "Eccentricity": f"{o['e']:.3f}",
            "Period": f"{o['period']:,.0f} s" if math.isfinite(o["period"]) else "—",
            "Inclination": f"{o['inclination_deg']:.1f}°", "Propellant margin": f"{fr.dv_left:,.0f} m/s",
            "Outcome": fr.events[-1][0] if fr.events else "—"}
