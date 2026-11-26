"""
Other steady-flow devices in the feed system.

Valve / orifice: adiabatic throttling (h_in = h_out), compressible orifice
equation with discharge coefficient Cd. Chokes when p_down/p_up falls below
the critical ratio (2/(g+1))^(g/(g-1)).

TODO ideas for more SSSF components:
  * turbopump (pump + turbine power balance) for a pump-fed engine
  * regenerative cooling jacket as a heat exchanger (heats propellant, cools wall)
"""
from __future__ import annotations
import math

from .gas import IdealGas


def critical_pressure_ratio(g):
    return (2.0 / (g + 1.0)) ** (g / (g - 1.0))


def orifice_mass_flow(p_up, T_up, p_down, area, gas: IdealGas, cd=1.0):
    """Mass flow through a valve/orifice [kg/s]. No reverse flow (check-valve assumption)."""
    if area <= 0.0 or p_up <= p_down:
        return 0.0
    g, R = gas.gamma, gas.R
    pr = max(p_down / p_up, critical_pressure_ratio(g))   # clamp -> choked flow
    scale = 1.0
    if pr > 1.0 - 1e-3:       # linearise the sqrt singularity as the pressures equalise (helps the ODE solver)
        scale = (1.0 - pr) / 1e-3
        pr = 1.0 - 1e-3
    term = (2.0 * g / ((g - 1.0) * R * T_up)) * (pr ** (2.0 / g) - pr ** ((g + 1.0) / g))
    return scale * cd * area * p_up * math.sqrt(max(term, 0.0))


# --------------------------------------------------------------------------
# Liquid-side devices (full-engine model)
# --------------------------------------------------------------------------
DP_LIN = 2000.0   # Pa


def liquid_line_flow(dp, rho, K):
    """
    Incompressible flow through resistances in series:  dp = K * mdot^2 / (2*rho)
    where K = sum(1/(Cd*A)^2) [1/m^4].  Returns mdot [kg/s]; zero for dp <= 0 (check valve).
    """
    if dp <= 0.0 or not math.isfinite(K) or K <= 0.0:
        return 0.0
    if dp < DP_LIN:           # linearise the sqrt singularity near zero flow (helps the ODE solver)
        return math.sqrt(2.0 * rho * DP_LIN / K) * dp / DP_LIN
    return math.sqrt(2.0 * rho * dp / K)


def orifice_K(cda):
    """Resistance coefficient of a valve / injector orifice with effective area Cd*A."""
    return float("inf") if cda <= 1e-12 else 1.0 / (cda * cda)


def pump_power(mdot, p_in, p_out, rho, efficiency):
    """SSSF incompressible pump: W = mdot * v * (p_out - p_in) / eta  [W]."""
    return mdot * max(p_out - p_in, 0.0) / (rho * max(efficiency, 1e-6))
