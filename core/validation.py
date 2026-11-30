"""
Validation / conservation checks (Section 6 of the project brief).

Each check returns a dict with a residual and pass/fail so the UI and the
report can both show quantitative evidence.
"""
from __future__ import annotations
import numpy as np

_trapz = getattr(np, "trapezoid", None) or np.trapz  # numpy 1.x / 2.x compatible

from .gas import IdealGas
from .nozzle import NozzleGeometry, solve_nozzle
from .transient import EngineConfig, SimResult, simulate, steady_chamber_pressure


def chamber_mass_balance(res: SimResult):
    """Δm_chamber (from the state) vs ∫ṁ_in dt − ∫ṁ_out dt (flows integrated alongside the ODE)."""
    dm_stored = res.m_c[-1] - res.m_c[0]
    net_in = res.M_in[-1] - res.M_out[-1]
    scale = max(abs(res.M_in[-1]), abs(res.M_out[-1]), res.m_c[0], 1e-12)
    rel = abs(dm_stored - net_in) / scale
    return {"check": "Chamber mass balance", "stored": dm_stored, "net_in": net_in,
            "rel_error": rel, "passed": rel < 1e-4}


def chamber_energy_balance(res: SimResult):
    """ΔU_chamber (from states, U = m cv T) vs E_in - E_out + Q (from integrated fluxes)."""
    cv = res.config.gas.cv
    U0 = cv * res.m_c[0] * res.T_c[0]
    dU = cv * res.m_c[-1] * res.T_c[-1] - U0
    net = res.E_in[-1] - res.E_out[-1] + res.Q[-1]
    rel = abs(dU - net) / max(abs(res.E_in[-1]), abs(res.E_out[-1]), abs(U0), 1e-12)
    return {"check": "Chamber energy balance", "stored": dU, "net_in": net,
            "rel_error": rel, "passed": rel < 1e-4}


def system_mass_balance(res: SimResult):
    """Blowdown only: m_tank + m_chamber + M_out (expelled) must equal the initial total."""
    if res.config.feed_mode != "blowdown":
        return None
    total = res.m_t + res.m_c + res.M_out
    rel = np.max(np.abs(total - total[0])) / total[0]
    return {"check": "Tank+chamber mass conservation", "rel_error": rel, "passed": rel < 1e-6}


def nozzle_energy_check(p0, T0, pb, gas: IdealGas, geom: NozzleGeometry):
    """SSSF energy equation: h0 = h_e + Ve^2/2 (adiabatic, no work)."""
    s = solve_nozzle(p0, T0, pb, gas, geom)
    if s.mdot == 0:
        return {"check": "Nozzle SSSF energy", "rel_error": 0.0, "passed": True}
    h0 = gas.cp * T0
    he = gas.cp * s.Te + 0.5 * s.Ve**2
    rel = abs(h0 - he) / h0
    return {"check": "Nozzle SSSF energy", "rel_error": rel, "passed": rel < 1e-9}


def nozzle_mass_check(p0, T0, pb, gas: IdealGas, geom: NozzleGeometry):
    """mdot at throat (choked formula) equals rho_e*Ve*Ae at exit."""
    s = solve_nozzle(p0, T0, pb, gas, geom)
    if s.mdot == 0:
        return {"check": "Nozzle SSSF mass", "rel_error": 0.0, "passed": True}
    mdot_exit = s.pe / (gas.R * s.Te) * s.Ve * geom.Ae
    rel = abs(mdot_exit - s.mdot) / s.mdot
    return {"check": "Nozzle SSSF mass", "rel_error": rel, "passed": rel < 1e-6}


def steady_state_check(res: SimResult):
    """Pump-fed, adiabatic: late-burn p_c should approach the analytical value."""
    cfg = res.config
    if cfg.feed_mode != "pump" or cfg.hA_wall != 0:
        return None
    idx = np.searchsorted(res.t, cfg.valve_close_time) - 2
    if idx < 1:
        return None
    p_an = steady_chamber_pressure(cfg)
    if p_an <= cfg.ambient_pressure * 1.9:      # throttled to (almost) nothing: nozzle not choked, formula n/a
        return None
    rel = abs(res.p_c[idx] - p_an) / p_an
    return {"check": "Steady p_c vs analytical", "sim": res.p_c[idx], "analytical": p_an,
            "rel_error": rel, "passed": rel < 1e-2}


def solver_sensitivity(cfg: EngineConfig):
    """Re-run with looser/tighter tolerance; total impulse should barely change."""
    a = simulate(cfg, rtol=1e-5, atol=1e-7).total_impulse
    b = simulate(cfg, rtol=1e-10, atol=1e-12).total_impulse
    rel = abs(a - b) / max(abs(b), 1e-12)
    return {"check": "Solver tolerance sensitivity (total impulse)", "rel_error": rel, "passed": rel < 1e-3}


def run_all(res: SimResult):
    cfg = res.config
    k = int(np.argmax(res.p_c))
    checks = [chamber_mass_balance(res), chamber_energy_balance(res), system_mass_balance(res),
              steady_state_check(res),
              nozzle_energy_check(res.p_c[k], res.T_c[k], res.pa[k], cfg.gas, cfg.nozzle),
              nozzle_mass_check(res.p_c[k], res.T_c[k], res.pa[k], cfg.gas, cfg.nozzle)]
    return [c for c in checks if c is not None]


# ==========================================================================
# Full-engine checks
# ==========================================================================
def engine_checks(res):
    """Conservation and consistency checks for a FullEngineResult."""
    from .engine import steady_operating_point
    cfg = res.config
    out = []

    total = res.m_ft + res.m_ot + res.m_c + res.M_out + res.M_gg
    rel = float(np.max(np.abs(total - total[0])) / total[0])
    out.append({"check": "Tanks + chamber + exhaust " + ("+ gas generator " if cfg.turbopump.cycle == "gas_generator" else "")
                + "mass conservation", "rel_error": rel, "passed": rel < 1e-6})

    dU = res.U[-1] - res.U[0]
    net = res.E_in[-1] - res.E_out[-1]
    rel = abs(dU - net) / max(abs(res.E_in[-1]), abs(res.E_out[-1]), abs(res.U[0]), 1e-12)
    out.append({"check": "Chamber energy balance (ΔU = ΣH_in − ΣH_out)", "rel_error": rel, "passed": rel < 1e-4})

    k = res.steady_index()
    if cfg.cooling == "regen" and res.mdot_f[k] > 0:
        js = res.jackets[k]
        fuel = cfg.propellant.fuel
        q_cool = res.mdot_f[k] * fuel.cp * (js.T_out - fuel.T_tank)
        rel = abs(q_cool - js.Q_total) / max(abs(js.Q_total), 1.0)
        out.append({"check": "Jacket: wall heat = fuel enthalpy rise", "rel_error": rel, "passed": rel < 1e-6})

    ss = steady_operating_point(cfg, pa=res.pa[k])
    tanks_ok = res.m_ft[k] > 0.02 * cfg.m_fuel_tank0 and res.m_ot[k] > 0.02 * cfg.m_ox_tank0
    settled = res.burn_mask().sum() > 3 and abs(res.p_c[k] - res.p_c[k - 2]) < 1e-3 * res.p_c[k]
    if not (tanks_ok and settled):
        ss = None        # no steady state to compare against (tank ran dry or burn too short to settle)
    if ss is not None and res.burn_mask().any():
        rel = abs(res.p_c[k] - ss["p_c"]) / ss["p_c"]
        out.append({"check": "Steady p_c: ODE vs algebraic flow balance", "rel_error": rel, "passed": rel < 1e-2})
    prop = cfg.propellant
    if (ss is not None and res.burn_mask().any() and prop.of_min <= res.of_in[k] <= prop.of_max
            and cfg.film_fraction == 0.0      # film fuel does not burn, so c*(O/F) no longer applies
            and res.regime[k].startswith(("Ideally", "Over-expanded", "Under-expanded", "Normal shock"))):
        # c* relation: p_c*At = mdot*c*   (choked nozzle, mixture ratio inside the combustion table)
        cstar = cfg.propellant.c_star(res.of_in[k])
        rel = abs(res.p_c[k] * cfg.nozzle.At - res.mdot_out[k] * cstar) / (res.p_c[k] * cfg.nozzle.At)
        out.append({"check": "p_c·A_t = ṁ·c* at steady state", "rel_error": rel, "passed": rel < 1e-2})

    out.append(nozzle_energy_check(res.p_c[k], res.T_c[k], res.pa[k], res.gases[k], cfg.nozzle))
    out.append(nozzle_mass_check(res.p_c[k], res.T_c[k], res.pa[k], res.gases[k], cfg.nozzle))
    return out
