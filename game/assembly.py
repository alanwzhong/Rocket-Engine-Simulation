"""
Engine Explorer workbench: the parts catalogue, the slots they attach to, and how a part maps onto the
Full Engine Lab controls.

Every part variant is a small set of Full Engine Lab control values (in the units the sliders show). The
values go through the same limits as the sliders (SETTINGS, which app.py also uses to draw those sliders),
so a part can never put a control outside its range. Parts only touch the controls they name; every other
lab setting is left as it is.

The assembly itself is a plain dict, kept in session state by the app:
    {"slots": {slot_id: variant_id}, "history": [previous "slots" dicts]}
All the rules (which slot takes which part, undo, reset) live here, with no Streamlit imports, so the tests
can check them directly and the browser only ever *proposes* a placement.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


# ---------------------------------------------------------------- control limits (shared with the lab sliders)
@dataclass(frozen=True)
class Setting:
    key: str                      # control name after the page prefix ("eps" -> widget key "fe_eps")
    label: str                    # as on the slider
    unit: str = ""
    lo: float = 0.0
    hi: float = 1.0
    step: float = 1.0
    default: float | str = 0.0
    cfg_field: str = ""           # config field a mission can lock (Mission.locked uses these names)
    options: tuple = ()           # non-empty: a choice, not a number
    option_labels: dict = field(default_factory=dict)

    def clamp(self, value):
        """Snap a value onto the slider: inside [lo, hi], on the step grid, same type as the slider."""
        if self.options:
            if value not in self.options:
                raise ValueError(f"{self.label}: '{value}' is not one of {', '.join(map(str, self.options))}")
            return value
        try:
            v = float(value)
        except (TypeError, ValueError, OverflowError):
            v = math.nan
        if not math.isfinite(v):
            raise ValueError(f"{self.label} must be a number between {self.lo:g} and {self.hi:g}.")
        v = min(max(v, self.lo), self.hi)
        n = round((v - self.lo) / self.step)
        v = min(self.lo + n * self.step, self.hi)
        if isinstance(self.default, int) and float(self.step).is_integer():
            return int(round(v))
        return round(v, 6)

    def show(self, value):
        if value is None:
            return "—"
        if self.options:
            return self.option_labels.get(value, str(value))
        v = float(value)
        txt = f"{v:g}" if self.step >= 1 else f"{v:.{max(0, len(f'{self.step:g}'.split('.')[-1]))}f}"
        return f"{txt} {self.unit}".strip()


CYCLE_LABELS = {"none": "No turbine (pump pressures imposed)", "gas_generator": "Gas generator",
                "expander": "Expander"}
COOLING_LABELS = {"regen": "Regenerative (fuel in wall channels)", "none": "None (bare wall)"}

FULL_SETTINGS = {s.key: s for s in [
    Setting("eps", "Expansion ratio Ae/At", "", 1.5, 100.0, 0.5, 6.0, "expansion_ratio"),
    Setting("half", "Nozzle cone half-angle α", "deg", 8.0, 30.0, 0.5, 15.0, "half_angle_div_deg"),
    Setting("fv", "Fuel mixing valve", "%", 0, 100, 1, 100, "fuel_valve"),
    Setting("ov", "LOX mixing valve", "%", 0, 100, 1, 100, "ox_valve"),
    Setting("injf", "Injector fuel orifices Cd·A", "mm²", 5.0, 400.0, 1.0, 55.0, "inj_cda_fuel"),
    Setting("injo", "Injector LOX orifices Cd·A", "mm²", 5.0, 400.0, 1.0, 90.0, "inj_cda_ox"),
    Setting("cool", "Cooling", "", default="regen", cfg_field="cooling", options=("regen", "none"),
            option_labels=COOLING_LABELS),
    Setting("nch", "Number of channels", "", 20, 300, 5, 100, "n_channels"),
    Setting("wch", "Channel width", "mm", 0.5, 4.0, 0.1, 1.2, "channel_width"),
    Setting("hch", "Channel height", "mm", 0.5, 8.0, 0.1, 2.5, "channel_height"),
    Setting("film", "Film cooling (share of fuel)", "%", 0, 25, 1, 0, "film_fraction"),
    Setting("cyc", "What drives the pumps?", "", default="none", cfg_field="cycle",
            options=("none", "gas_generator", "expander"), option_labels=CYCLE_LABELS),
    Setting("etat", "Turbine efficiency", "", 0.3, 0.85, 0.05, 0.6, "turbine_efficiency"),
    Setting("etam", "Mechanical efficiency", "", 0.8, 1.0, 0.01, 0.95, "mechanical_efficiency"),
    Setting("prgg", "Turbine pressure ratio (gas generator)", "", 2.0, 40.0, 0.5, 20.0, "pressure_ratio"),
    Setting("tin", "Turbine inlet temperature", "K", 600.0, 1200.0, 10.0, 900.0, "turbine_inlet_temperature"),
    Setting("prex", "Turbine pressure ratio (expander)", "", 1.05, 3.0, 0.05, 1.4, "pressure_ratio"),
]}

BASIC_SETTINGS = {s.key: s for s in [
    Setting("eps", "Expansion ratio Ae/At", "", 1.0, 200.0, 0.5, 8.0, "expansion_ratio"),
    Setting("thr", "Throttle / valve opening", "", 0.0, 1.0, 0.05, 1.0, "throttle"),
]}


def lab_settings(lab: str) -> dict:
    return FULL_SETTINGS if lab == "full" else BASIC_SETTINGS


def slider_args(lab: str, key: str):
    """(min, max, step) for st.slider, so the lab sliders and the parts share one set of limits."""
    s = lab_settings(lab)[key]
    return s.lo, s.hi, s.step


# ---------------------------------------------------------------- part types, slots and variants
@dataclass(frozen=True)
class PartType:
    key: str
    name: str
    icon: str          # Material Symbols name (no colons)
    slot: str          # the one slot this part attaches to


@dataclass(frozen=True)
class Slot:
    key: str
    name: str          # label on the canvas
    accepts: str       # PartType.key
    where: str         # what physically mounts there


@dataclass(frozen=True)
class Variant:
    key: str
    part: str          # PartType.key
    name: str
    effect: str        # one line: what it does to the engine
    settings: dict     # control key -> value (slider units)


PART_TYPES = {p.key: p for p in [
    PartType("nozzle", "Nozzle", "air", "nozzle_flange"),
    PartType("jacket", "Cooling jacket", "ac_unit", "chamber_wall"),
    PartType("turbopump", "Turbopump", "settings", "pump_bay"),
    PartType("valves", "Valves & injector", "valve", "injector_head"),
]}

SLOTS = {s.key: s for s in [
    Slot("injector_head", "Feed valves & injector head", "valves",
         "the mixing valves and the injector plate at the top of the chamber"),
    Slot("pump_bay", "Turbopump bay", "turbopump", "the shaft that drives both propellant pumps"),
    Slot("chamber_wall", "Chamber & nozzle wall", "jacket", "the liner that wraps the chamber and nozzle"),
    Slot("nozzle_flange", "Nozzle flange (throat)", "nozzle", "the flange just downstream of the throat"),
]}

VARIANTS = {v.key: v for v in [
    Variant("nz_sea", "nozzle", "Sea-level bell (ε 4)",
            "Short and stubby: flows full at sea level, gives up Isp at altitude.", {"eps": 4.0, "half": 15.0}),
    Variant("nz_bal", "nozzle", "Balanced bell (ε 8)",
            "A compromise: slightly over-expanded on the pad, good up to ~10 km.", {"eps": 8.0, "half": 15.0}),
    Variant("nz_alt", "nozzle", "Altitude bell (ε 20)",
            "Big exit: more Isp high up, but the flow may separate at sea level.", {"eps": 20.0, "half": 12.0}),
    Variant("nz_vac", "nozzle", "Vacuum bell (ε 60)",
            "For space only: best vacuum Isp, separates badly in thick air.", {"eps": 60.0, "half": 10.0}),
    Variant("cj_bare", "jacket", "Bare wall (uncooled)",
            "No coolant: lighter and simpler, but the liner heats until it fails.", {"cool": "none"}),
    Variant("cj_std", "jacket", "Regen jacket, 100 channels",
            "Fuel flows through 100 wall channels and carries the heat back to the chamber.",
            {"cool": "regen", "nch": 100, "wch": 1.2, "hch": 2.5, "film": 0}),
    Variant("cj_deep", "jacket", "Regen jacket, deep channels",
            "More, deeper channels: a cooler wall, paid for with a larger pressure drop.",
            {"cool": "regen", "nch": 150, "wch": 0.6, "hch": 3.0, "film": 0}),
    Variant("cj_film", "jacket", "Regen jacket + 8% film",
            "Sprays some fuel along the wall as a protective film; that fuel does not burn, so Isp drops.",
            {"cool": "regen", "nch": 100, "wch": 1.2, "hch": 2.5, "film": 8}),
    Variant("tp_none", "turbopump", "No turbine",
            "The pump pressures are simply imposed: no turbine power balance to satisfy.", {"cyc": "none"}),
    Variant("tp_gg", "turbopump", "Gas-generator turbopump",
            "Burns a little extra propellant to spin the turbine and dumps it: robust, costs system Isp.",
            {"cyc": "gas_generator", "etat": 0.6, "etam": 0.95, "prgg": 20.0, "tin": 900.0}),
    Variant("tp_exp", "turbopump", "Expander turbopump",
            "Spins the turbine with fuel heated in the cooling jacket: closed cycle, needs enough wall heat.",
            {"cyc": "expander", "etat": 0.7, "etam": 0.95, "prex": 1.4}),
    Variant("vi_full", "valves", "Full-open valves",
            "Both mixing valves wide open: maximum flow at the pumps' natural mixture ratio.", {"fv": 100, "ov": 100}),
    Variant("vi_rich", "valves", "Fuel-rich trim (LOX 80%)",
            "Less oxygen: a cooler, lighter exhaust that often gives a better Isp.", {"fv": 100, "ov": 80}),
    Variant("vi_throttle", "valves", "Throttled to 70%",
            "Both valves at 70%: lower flow, lower chamber pressure and thrust.", {"fv": 70, "ov": 70}),
    Variant("vi_big", "valves", "High-flow injector",
            "Larger orifices: less injector pressure drop, so more flow for the same pumps.",
            {"fv": 100, "ov": 100, "injf": 80.0, "injo": 130.0}),
]}


# ---------------------------------------------------------------- placement rules
def check_drop(variant_key: str, slot_key: str) -> tuple:
    """(ok, reason). Every part attaches to exactly one kind of slot."""
    v = VARIANTS.get(variant_key)
    s = SLOTS.get(slot_key)
    if v is None:
        return False, f"Unknown part '{variant_key}'."
    if s is None:
        return False, f"Unknown slot '{slot_key}'."
    if s.accepts == v.part:
        return True, f"{v.name} attaches to the {s.name.lower()}."
    right = SLOTS[PART_TYPES[v.part].slot]
    return False, (f"A {PART_TYPES[v.part].name.lower()} cannot mount on the {s.name.lower()} ({s.where}). "
                   f"It attaches to the {right.name.lower()}.")


def new_assembly() -> dict:
    return {"slots": {}, "history": []}


def place(state: dict, variant_key: str, slot_key: str) -> tuple:
    """Place (or replace) a part. Returns (new_state, ok, message); an invalid drop leaves the state unchanged."""
    ok, why = check_drop(variant_key, slot_key)
    if not ok:
        return state, False, why
    old = state["slots"].get(slot_key)
    if old == variant_key:
        return state, True, f"{VARIANTS[variant_key].name} is already fitted."
    slots = dict(state["slots"])
    slots[slot_key] = variant_key
    msg = (f"Replaced {VARIANTS[old].name} with {VARIANTS[variant_key].name}." if old
           else f"Fitted {VARIANTS[variant_key].name} to the {SLOTS[slot_key].name.lower()}.")
    return {"slots": slots, "history": state["history"] + [dict(state["slots"])]}, True, msg


def remove(state: dict, slot_key: str) -> tuple:
    if slot_key not in state["slots"]:
        return state, False, "That slot is already empty."
    slots = dict(state["slots"])
    name = VARIANTS[slots.pop(slot_key)].name
    return {"slots": slots, "history": state["history"] + [dict(state["slots"])]}, True, f"Removed {name}."


def undo(state: dict) -> tuple:
    if not state["history"]:
        return state, False, "Nothing to undo."
    return {"slots": dict(state["history"][-1]), "history": state["history"][:-1]}, True, "Undid the last change."


def reset(state: dict) -> tuple:
    """Clear fitted parts while retaining the ability to undo a previous edit."""
    if not state["slots"]:
        return state, False, "The assembly is already empty."
    return {"slots": {}, "history": state["history"] + [dict(state["slots"])]}, True, "Cleared every slot."


# ---------------------------------------------------------------- mapping onto the lab
def assembly_settings(state: dict) -> dict:
    """Control values the fitted parts set (validated through the slider limits). Other controls: untouched."""
    out = {}
    for slot_key, variant_key in state["slots"].items():
        for key, value in VARIANTS[variant_key].settings.items():
            out[key] = FULL_SETTINGS[key].clamp(value)
    return out


# control key -> (mission_config choice name, factor from slider units to SI); "pr" depends on the fitted cycle
CHOICE_FIELDS = {"eps": ("expansion_ratio", 1.0), "half": ("half_angle_div_deg", 1.0),
                 "fv": ("fuel_valve", 0.01), "ov": ("ox_valve", 0.01),
                 "injf": ("inj_cda_fuel", 1e-6), "injo": ("inj_cda_ox", 1e-6),
                 "cool": ("cooling", None), "nch": ("n_channels", None), "wch": ("channel_width", 1e-3),
                 "hch": ("channel_height", 1e-3), "film": ("film_fraction", 0.01), "cyc": ("cycle", None),
                 "etat": ("turbine_efficiency", 1.0), "etam": ("mechanical_efficiency", 1.0),
                 "tin": ("turbine_inlet_temperature", 1.0)}


def parts_choices(slots: dict) -> dict:
    """
    The mission choices (game.missions.mission_config names, SI units) that a set of fitted parts makes:
    {slot_id: variant_id} -> {"expansion_ratio": 8.0, "fuel_valve": 1.0, "cycle": "expander", ...}.
    """
    settings = assembly_settings({"slots": slots})
    out = {}
    for key, value in settings.items():
        if key in ("prgg", "prex"):
            if (key == "prgg") == (settings.get("cyc") == "gas_generator"):
                out["pressure_ratio"] = float(value)
            continue
        name, factor = CHOICE_FIELDS[key]
        out[name] = value if factor is None else float(value) * factor
    return out


def missing_slots(slots: dict) -> list:
    """Names of the slots that have no part fitted yet."""
    return [s.name for k, s in SLOTS.items() if k not in slots]


def changes(settings: dict, current: dict) -> list:
    """[(label, now, after)] for the controls a set of values would change, in slider units."""
    rows = []
    for key, value in settings.items():
        s = FULL_SETTINGS[key]
        now = current.get(key, s.default)
        if now != value:
            rows.append((s.label, s.show(now), s.show(value)))
    return rows


# ---------------------------------------------------------------- inputs editable from the 3-D player
PLAYER_INPUTS = {
    "full": [dict(group="nozzle", title="Nozzle", key="eps", presets=[4.0, 6.0, 8.0, 12.0, 20.0]),
             dict(group="valves", title="Fuel valve", key="fv", presets=[60, 80, 100]),
             dict(group="valves", title="LOX valve", key="ov", presets=[45, 60, 80, 100])],
    "basic": [dict(group="nozzle", title="Nozzle", key="eps", presets=[2.0, 4.0, 8.0, 16.0, 40.0]),
              dict(group="valves", title="Valve opening", key="thr", presets=[0.5, 0.75, 1.0])],
}


def player_inputs(lab: str, current: dict, locked: dict | None = None) -> list:
    """The editable inputs shown next to the 3-D model, with their limits, presets and lock state."""
    locked = locked or {}
    out = []
    for spec in PLAYER_INPUTS[lab]:
        s = lab_settings(lab)[spec["key"]]
        out.append(dict(spec, label=s.label, unit=s.unit, lo=s.lo, hi=s.hi, step=s.step,
                        value=current.get(spec["key"], s.default),
                        locked=s.cfg_field in locked,
                        lock_reason="Fixed by this mission." if s.cfg_field in locked else ""))
    return out


def validate_inputs(lab: str, values: dict, locked: dict | None = None) -> tuple:
    """(accepted {key: value}, rejected [(key, reason)]): only known, unlocked inputs, snapped onto the slider."""
    locked = locked or {}
    allowed = {spec["key"] for spec in PLAYER_INPUTS[lab]}
    ok, bad = {}, []
    for key, value in (values or {}).items():
        s = lab_settings(lab).get(key)
        if key not in allowed or s is None:
            bad.append((key, "Not an input you can change here."))
        elif s.cfg_field in locked:
            bad.append((key, f"{s.label} is fixed by this mission."))
        else:
            try:
                ok[key] = s.clamp(value)
            except ValueError as e:
                bad.append((key, str(e)))
    return ok, bad
