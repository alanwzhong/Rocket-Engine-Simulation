"""
Check the connection between hangar hardware and the existing transient solver.

Use relative scientific expectations so harmless numerical differences between SciPy versions are allowed.
"""
from __future__ import annotations

import json

import pytest

from game.test_stand import CATALOG, fire_engine, launch_ratings, stand_config

BASE = {"fuel": "methane", "fuelValve": 100, "oxygenValve": 100, "ratio": 8, "altitude": 0}


def test_altitude_burn():
    sea = fire_engine(BASE)
    space = fire_engine(dict(BASE, altitude=86))
    assert sea["values"]["ambient"] == pytest.approx(101.325)
    assert space["values"]["ambient"] == 0
    assert space["values"]["thrust"] > sea["values"]["thrust"]
    assert len(sea["trace"]) == len(sea["time"]) >= 100
    assert sea["time"][0] == 0 and sea["time"][-1] == 2.5
    assert 0 < sea["values"]["impulse"] < max(sea["trace"]) * 2.5
    json.dumps(sea, allow_nan=False)


def test_parts_change_their_own_readings():
    stock = fire_engine(BASE)["values"]
    assert fire_engine(dict(BASE, upgrades=["pump"]))["values"]["pressure"] > stock["pressure"]
    assert fire_engine(dict(BASE, upgrades=["film"]))["values"]["wall"] < stock["wall"]
    assert fire_engine(dict(BASE, upgrades=["extension"]))["values"]["ratio"] == 2 * stock["ratio"]
    assert fire_engine(dict(BASE, upgrades=["bearings"]))["values"]["pump"] < stock["pump"]
    assert fire_engine(dict(BASE, upgrades=["injector"]))["values"]["flow"] > stock["flow"]
    uncooled = fire_engine(dict(BASE, cooling=False))
    assert uncooled["values"]["wall"] > stock["wall"] and uncooled["warnings"]


@pytest.mark.parametrize("settings", [{"altitude": 90}, {"fuel": "water"}, {"ratio": 0}, {"upgrades": ["unknown"]},
                                      {"fuelValve": 0}, {"oxygenValve": float("nan")}])
def test_untrusted_experiment_controls(settings):
    with pytest.raises(ValueError):
        stand_config({**BASE, **settings})


def test_flight_ratings_match_the_test_stand():
    ratings = launch_ratings()
    assert len(ratings) == 32
    for key in ("", "pump", "bearings,extension,film,injector,pump"):
        run = fire_engine(dict(BASE, upgrades=key.split(",") if key else []))
        assert ratings[key]["thrust"] == pytest.approx(run["values"]["thrust"] * 1000, rel=1e-4)
        assert ratings[key]["isp"] == pytest.approx(run["values"]["isp"], rel=1e-4)


@pytest.mark.parametrize("slot,metric", [("pump", "pressure"), ("film", "wall"), ("extension", "ratio"),
                                         ("bearings", "pump"), ("injector", "flow"), ("liner", "wall"),
                                         ("channels", "coolantDrop"), ("valves", "of")])
def test_every_tray_variant_changes_the_simulation(slot, metric):
    """Each tray option changes its advertised parameter relative to stock and other variants."""
    values = [fire_engine(BASE)["values"][metric]]
    for item in CATALOG[slot]["items"]:
        run = fire_engine(dict(BASE, upgrades=[item["id"]]))
        values.append(run["values"][metric])
    assert len(set(round(value, 2) for value in values)) == 4


def test_slot_validation_and_combined_hardware():
    """Different categories can coexist, while conflicting or duplicate selections are invalid."""
    for upgrades in (["pump", "pump_eco"], ["film", "film"], ["unknown"]):
        with pytest.raises(ValueError):
            stand_config(dict(BASE, upgrades=upgrades))
    fitted = [group["items"][-1]["id"] for group in CATALOG.values()]
    assert len(set(fitted)) == 8
    result = fire_engine(dict(BASE, upgrades=fitted))
    assert result["values"]["wallLimit"] == 1200
    assert result["values"]["ratio"] == 16
    json.dumps(result, allow_nan=False)


def test_custom_flight_profile_is_independent_of_test_altitude():
    settings = dict(BASE, fuel="kerosene", fuelValve=92, upgrades=["pump_sport", "film_light", "bell_short"])
    sea = fire_engine(settings)
    vacuum = fire_engine(dict(settings, altitude=86))
    assert sea["flight"] == pytest.approx(vacuum["flight"])
    assert sea["flight"]["thrust"] == pytest.approx(1000 * sea["values"]["thrust"], rel=1e-4)
    assert sea["flight"]["vacIsp"] == pytest.approx(vacuum["values"]["isp"], rel=1e-4)
    assert sea["flight"]["vacuum"] > sea["flight"]["thrust"]
    assert sea["flight"]["pump"] > 0
    assert sea["flight"]["limit"] > 0
