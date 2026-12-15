"""
Orbital Frontier combustion test stand.

Translate discrete game hardware and bounded experiment controls into the existing transient engine model.
Keep only a small set of telemetry samples for the browser.
"""
from __future__ import annotations

import math
from functools import lru_cache
from itertools import combinations

import numpy as np

from core.atmosphere import pressure
from core.combustion import PROPELLANTS
from core.engine import FullEngineConfig, simulate_engine, steady_operating_point
from core.nozzle import NozzleGeometry


FUELS = {"methane": "LOX / Methane", "hydrogen": "LOX / Hydrogen", "kerosene": "LOX / RP-1 (kerosene)"}
UPGRADES = {"pump", "film", "extension", "bearings", "injector"}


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
    if not isinstance(upgrades, list) or not set(upgrades) <= UPGRADES:
        raise ValueError("Invalid engine options")
    ratio = _number(settings, "ratio", 3, 12) * (2 if "extension" in upgrades else 1)
    cfg = FullEngineConfig(PROPELLANTS[FUELS[settings["fuel"]]], NozzleGeometry(0.060, ratio),
                           ambient_pressure=pressure(_number(settings, "altitude", 0, 86) * 1000),
                           fuel_valve=_number(settings, "fuelValve", 55, 100) / 100,
                           ox_valve=_number(settings, "oxygenValve", 55, 100) / 100,
                           cooling="none" if settings.get("cooling") is False else "regen")
    if "pump" in upgrades:
        cfg.p_fuel_supply *= 1.1
        cfg.p_ox_supply *= 1.1
    if "film" in upgrades:
        cfg.film_fraction = 0.1
    if "bearings" in upgrades:
        cfg.pump_efficiency = 0.8
    if "injector" in upgrades:
        cfg.inj_cda_fuel *= 1.15
        cfg.inj_cda_ox *= 1.15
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
        "ratio": cfg.nozzle.expansion_ratio,
    }
    if not all(math.isfinite(x) for x in metrics.values()) or not np.isfinite(result.thrust).all():
        raise ValueError("No valid operating point")
    return {"values": {name: float(value) for name, value in metrics.items()},
            "time": result.t.round(5).tolist(), "trace": (result.thrust / 1000).round(4).tolist(),
            "regime": result.regime[k], "warnings": result.warnings}


@lru_cache(maxsize=1)
def launch_ratings():
    """Cache sea-level ratings for every combination of the five optional engine components."""
    ratings = {}
    for count in range(len(UPGRADES) + 1):
        for options in combinations(sorted(UPGRADES), count):
            cfg = stand_config({"fuel": "methane", "fuelValve": 100, "oxygenValve": 100, "ratio": 8,
                                "altitude": 0, "upgrades": list(options)})
            point = steady_operating_point(cfg)
            ratings[",".join(options)] = {"thrust": float(point["nozzle"].thrust),
                                          "isp": float(point["isp_system"])}
    return ratings
