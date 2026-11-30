"""
Export run data as tables (pandas DataFrames / CSV text) for reports and external plotting.

Works for both result types (Basic Lab SimResult and Full Engine FullEngineResult). No Streamlit imports.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def history_frame(res) -> pd.DataFrame:
    """Every output time of a run as one row, SI-friendly engineering units in the column names."""
    full = getattr(res, "kind", "") == "full"
    cols = {
        "t [s]": res.t,
        "Ambient pressure [bar]": res.pa / 1e5,
        "Chamber pressure [bar]": res.p_c / 1e5,
        "Chamber temperature [K]": res.T_c,
        "Chamber gas mass [g]": res.m_c * 1000,
        "Mass flow in [kg/s]": res.mdot_in,
        "Nozzle mass flow [kg/s]": res.mdot_out,
        "Thrust [N]": res.thrust,
        "Isp [s]": res.isp,
        "Exit Mach [-]": res.Me,
        "Exit pressure [bar]": res.pe / 1e5,
        "Nozzle regime": res.regime,
        "Cumulative propellant in [kg]": res.M_in,
    }
    if getattr(res.config, "climb", None):
        cols["Altitude [km]"] = res.altitude / 1000
    if full:
        cols.update({
            "Injected O/F [-]": res.of_in,
            "Chamber O/F [-]": res.of_c,
            "Fuel flow [kg/s]": res.mdot_f,
            "Oxidizer flow [kg/s]": res.mdot_ox,
            "Valve stroke [-]": res.stroke,
            "Fuel tank [kg]": res.m_ft,
            "LOX tank [kg]": res.m_ot,
            "Heat to fuel [kW]": res.Q_regen / 1e3,
            "Fuel at injector [K]": res.T_fuel_inj,
            "Hottest wall [K]": res.T_wg_max,
            "Jacket pressure drop [bar]": res.dp_jacket / 1e5,
            "Injector dp fuel [bar]": res.dp_inj_fuel / 1e5,
            "Injector dp LOX [bar]": res.dp_inj_ox / 1e5,
            "Pump power [kW]": res.pump_power / 1e3,
            "Turbine power [kW]": res.turbine_power / 1e3,
            "Gas-generator flow [kg/s]": res.mdot_gg,
            "System Isp [s]": res.isp_system,
        })
    else:
        cols["Heat lost, cumulative [kJ]"] = -res.Q / 1e3
        if res.config.feed_mode == "blowdown":
            cols.update({"Tank pressure [bar]": res.p_t / 1e5, "Tank temperature [K]": res.T_t,
                         "Tank gas mass [kg]": res.m_t})
    return pd.DataFrame(cols)


def summary_frame(res) -> pd.DataFrame:
    """Settings and design-point numbers as a two-column table."""
    rows = [(k, v) for k, v in res.summary().items() if v is not None]
    return pd.DataFrame(rows, columns=["Quantity", "Value"])


def to_csv(df: pd.DataFrame) -> bytes:
    """UTF-8 CSV with a byte-order mark so Excel shows symbols like ṁ, γ and · correctly."""
    return df.to_csv(index=False).encode("utf-8-sig")


def rows_frame(rows: list) -> pd.DataFrame:
    """List of dicts (e.g. a sweep) to a DataFrame, NaN kept as empty cells in CSV."""
    return pd.DataFrame(rows).replace({np.inf: np.nan})
