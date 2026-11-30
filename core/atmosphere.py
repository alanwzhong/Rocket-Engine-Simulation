"""
U.S. Standard Atmosphere 1976 (0-86 km) and the altitude profile used for climbing burns.

ASSUMPTIONS
-----------
* Hydrostatic, dry ideal-gas air; geopotential altitude (the < 1.4 % difference from geometric
  altitude below 86 km is neglected).
* Piecewise-linear temperature layers. Above 86 km the pressure is taken as zero (vacuum).
* A "climb" is a PRESCRIBED altitude history: altitude rises linearly from h_start to h_end while
  the valves are open (no vehicle dynamics). It compresses a real ascent into the simulated burn so
  one run shows the nozzle passing from over- through ideally- to under-expanded flow.
"""
from __future__ import annotations

import math

G0 = 9.80665          # m/s^2
R_AIR = 287.053       # J/(kg K)
H_TOP = 86_000.0      # m, top of the model

# base geopotential altitude [m], base temperature [K], lapse rate [K/m]
_LAYERS = [(0.0, 288.15, -0.0065), (11_000.0, 216.65, 0.0), (20_000.0, 216.65, 0.0010),
           (32_000.0, 228.65, 0.0028), (47_000.0, 270.65, 0.0), (51_000.0, 270.65, -0.0028),
           (71_000.0, 214.65, -0.0020)]


def _base_pressures():
    p = [101325.0]
    for (h0, T0, a), (h1, _, _) in zip(_LAYERS[:-1], _LAYERS[1:]):
        p.append(_layer_p(p[-1], T0, a, h1 - h0))
    return p


def _layer_p(p_base, T_base, lapse, dh):
    if lapse == 0.0:
        return p_base * math.exp(-G0 * dh / (R_AIR * T_base))
    return p_base * (1.0 + lapse * dh / T_base) ** (-G0 / (R_AIR * lapse))


_P_BASE = _base_pressures()


def temperature(h: float) -> float:
    """Air temperature [K] at altitude h [m]."""
    h = min(max(h, 0.0), H_TOP)
    for h0, T0, a in reversed(_LAYERS):
        if h >= h0:
            return T0 + a * (h - h0)
    return _LAYERS[0][1]


def pressure(h: float) -> float:
    """Static air pressure [Pa] at altitude h [m]; 0 above 86 km."""
    if h >= H_TOP:
        return 0.0
    h = max(h, 0.0)
    for (h0, T0, a), p0 in zip(reversed(_LAYERS), reversed(_P_BASE)):
        if h >= h0:
            return _layer_p(p0, T0, a, h - h0)
    return _P_BASE[0]


# --------------------------------------------------------------------------
# Ambient pressure seen by a run (fixed, or climbing during the burn)
# --------------------------------------------------------------------------
def altitude_at(cfg, t: float):
    """Altitude [m] at time t for a climbing run, else None. Linear between valve opening and closing."""
    climb = getattr(cfg, "climb", None)
    if not climb:
        return None
    h0, h1 = climb
    span = max(cfg.valve_close_time - cfg.valve_open_time, 1e-9)
    frac = min(max((t - cfg.valve_open_time) / span, 0.0), 1.0)
    return h0 + (h1 - h0) * frac


def ambient_at(cfg, t: float) -> float:
    """Back pressure [Pa] the nozzle sees at time t."""
    h = altitude_at(cfg, t)
    return cfg.ambient_pressure if h is None else pressure(h)
