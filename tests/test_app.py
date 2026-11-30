"""Smoke tests for the Streamlit UI: every page renders and the main buttons run without an exception."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = os.path.join(ROOT, "app.py")


def _open(page):
    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.radio[0].set_value(page).run()
    return at


def _ok(at):
    assert not at.exception, [e.value for e in at.exception]


@pytest.mark.parametrize("page", ["Main Menu", "Assumptions", "Comparison Mode", "Sweep Mode", "Mission Mode"])
def test_page_renders(page):
    _ok(_open(page))


def test_basic_lab_runs_and_offers_downloads():
    at = _open("Free Play · Basic Lab")
    at.button[0].click().run()
    _ok(at)
    assert len(at.get("download_button")) == 2


@pytest.mark.parametrize("cycle", ["none", "gas_generator", "expander"])
def test_full_engine_runs_each_power_cycle(cycle):
    at = _open("Free Play · Full Engine Lab")
    at.sidebar.selectbox(key="fe_cyc").set_value(cycle).run()
    at.sidebar.selectbox(key="fe_pa").set_value("Climb during the burn (standard atmosphere)").run()
    at.button[0].click().run()
    _ok(at)
