"""
Orbital Frontier combustion test stand.

Translate discrete game hardware and bounded experiment controls into the existing transient engine model.
Keep only a small set of telemetry samples for the browser.
"""
from __future__ import annotations

import json
import math
from dataclasses import replace
from functools import lru_cache
from itertools import combinations
from pathlib import Path

import numpy as np

from core.atmosphere import pressure
from core.combustion import PROPELLANTS
from core.engine import FullEngineConfig, simulate_engine, steady_operating_point
from core.nozzle import NozzleGeometry


FUELS = {"methane": "LOX / Methane", "hydrogen": "LOX / Hydrogen", "kerosene": "LOX / RP-1 (kerosene)"}
# Precompute the five hangar rewards. Custom designs receive ratings with each test fire.
UPGRADES = {"pump", "film", "extension", "bearings", "injector"}
CATALOG = json.loads(Path(__file__).with_name("stand_parts.json").read_text(encoding="utf-8"))
_OPTIONS = {item["id"]: (slot, item["value"]) for slot, group in CATALOG.items() for item in group["items"]}


def _number(settings, key, low, high):
    value = settings.get(key)
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError(f"Invalid {key}")
    return float(value)


def stand_config(settings):
    """Build a fixed-altitude, single-engine experiment with a two-second firing schedule."""
    if not isinstance(settings, dict) or settings.get("fuel") not in FUELS:
        raise ValueError("Invalid test settings")
    upgrades = settings.get("upgrades", [])
    if not isinstance(upgrades, list) or len(upgrades) > len(CATALOG):
        raise ValueError("Invalid engine options")
    selected = {}
    for item in upgrades:
        if not isinstance(item, str) or item not in _OPTIONS:
            raise ValueError("Unknown test item")
        slot, value = _OPTIONS[item]
        if slot in selected:
            raise ValueError("Only one part fits in each slot")
        selected[slot] = value
    ratio = _number(settings, "ratio", 3, 12) * selected.get("extension", 1)
    cfg = FullEngineConfig(PROPELLANTS[FUELS[settings["fuel"]]], NozzleGeometry(0.060, ratio),
                           ambient_pressure=pressure(_number(settings, "altitude", 0, 86) * 1000),
                           fuel_valve=_number(settings, "fuelValve", 55, 100) / 100,
                           ox_valve=_number(settings, "oxygenValve", 55, 100) / 100,
                           cooling="none" if settings.get("cooling") is False else "regen")
    cfg.p_fuel_supply *= selected.get("pump", 1)
    cfg.p_ox_supply *= selected.get("pump", 1)
    cfg.film_fraction = selected.get("film", 0)
    cfg.pump_efficiency = selected.get("bearings", cfg.pump_efficiency)
    cfg.inj_cda_fuel *= selected.get("injector", 1)
    cfg.inj_cda_ox *= selected.get("injector", 1)
    fuel, oxygen = selected.get("valves", (1, 1))
    cfg.valve_cda_fuel *= fuel
    cfg.valve_cda_ox *= oxygen
    liner = selected.get("liner", cfg.jacket.material)
    cfg.jacket = replace(cfg.jacket, channel_height=cfg.jacket.channel_height * selected.get("channels", 1))
    if liner == "thin":
        cfg.jacket = replace(cfg.jacket, wall_thickness=cfg.jacket.wall_thickness / 2)
    else:
        cfg.jacket = replace(cfg.jacket, material=liner)
    return cfg


def fire_engine(settings):
    """Return settled readings, a thrust trace and model warnings, in display units."""
    cfg = stand_config(settings)
    result = simulate_engine(cfg, n_out=120, rtol=1e-6)
    k = result.steady_index()
    metrics = {
        "thrust": result.thrust[k] / 1000, "isp": result.isp_system[k],
        "chamber": result.T_c[k], "pressure": result.p_c[k] / 1e5,
        "wall": result.T_wg_max[result.full_burn()].max(), "pump": result.pump_power[k] / 1000,
        "of": result.of_in[k], "flow": result.mdot_out[k], "ambient": cfg.ambient_pressure / 1000,
        "exit": result.pe[k] / 1000, "impulse": result.total_impulse / 1000,
        "ratio": cfg.nozzle.expansion_ratio, "wallLimit": cfg.jacket.T_wall_limit,
        "coolantDrop": result.dp_jacket[k] / 1e5,
    }
    if not all(math.isfinite(x) for x in metrics.values()) or not np.isfinite(result.thrust).all():
        raise ValueError("No valid operating point")
    return {"values": {name: float(value) for name, value in metrics.items()},
            "time": result.t.round(5).tolist(), "trace": (result.thrust / 1000).round(4).tolist(),
            "regime": result.regime[k], "warnings": result.warnings, "flight": flight_profile(cfg)}


def flight_profile(cfg):
    """Rate the same engine at both flight endpoints, independently of the test altitude."""
    sea = steady_operating_point(replace(cfg, ambient_pressure=pressure(0)))
    vacuum = steady_operating_point(replace(cfg, ambient_pressure=0.0))
    jacket = sea["jacket"]
    profile = {
        "thrust": sea["nozzle"].thrust, "isp": sea["isp_system"],
        "vacuum": vacuum["nozzle"].thrust, "vacIsp": vacuum["isp_system"],
        "pump": sea["pump_power"] / 1000, "pressure": sea["p_c"] / 1e5,
        "wall": np.max(jacket.T_wg) if jacket is not None else sea["T_c"],
        "limit": cfg.jacket.T_wall_limit, "drop": jacket.dp / 1e5 if jacket is not None else 0,
    }
    if not all(math.isfinite(x) for x in profile.values()):
        raise ValueError("No valid flight rating")
    return {key: float(value) for key, value in profile.items()}


@lru_cache(maxsize=1)
def launch_ratings():
    """Cache launch and vacuum ratings for all combinations of the five hangar upgrades."""
    ratings = {}
    for count in range(len(UPGRADES) + 1):
        for options in combinations(sorted(UPGRADES), count):
            cfg = stand_config({"fuel": "methane", "fuelValve": 100, "oxygenValve": 100, "ratio": 8,
                                "altitude": 0, "upgrades": list(options)})
            ratings[",".join(options)] = flight_profile(cfg)
    return ratings
