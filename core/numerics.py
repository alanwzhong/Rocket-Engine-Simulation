"""
Numerical solution helper: robust ODE integration over one smooth segment.

The engine equations are STIFF (the chamber empties through the nozzle in well under a
millisecond while tanks drain over seconds) and some operating points are harsh
(start-up into vacuum, valves almost shut). No single solver is best everywhere, so a
short ladder of SciPy methods is tried in order; each gets a budget of right-hand-side
evaluations so a struggling method is abandoned instead of hanging the app.
"""
from __future__ import annotations

import warnings
import numpy as np
from scipy.integrate import solve_ivp


def output_times(t_end, n_out, events, window):
    """Uniform output grid plus extra points just after each valve event, so fast transients are resolved."""
    parts = [np.linspace(0.0, t_end, n_out)]
    for e in events:
        parts.append(e + np.linspace(0.0, window, 45))
    t = np.unique(np.concatenate(parts))
    return t[(t >= 0.0) & (t <= t_end)]


def segment_breaks(t_end, points, tol=1e-12):
    """Sorted segment boundaries in [0, t_end], merging near-duplicate ULP collisions cleanly."""
    raw = sorted([0.0, t_end, *[p for p in points if 0.0 < p < t_end]])
    breaks = [raw[0]]
    for b in raw[1:]:
        if b - breaks[-1] > tol:
            breaks.append(b)
    if breaks[-1] < t_end:
        if len(breaks) > 1 and t_end - breaks[-1] <= tol:
            breaks[-1] = t_end
        elif t_end - breaks[-1] > tol:
            breaks.append(t_end)
    return breaks


class _Budget(Exception):
    pass


def integrate(rhs, a, b, y0, t_eval, args, rtol, atol, max_step,
              methods=("BDF", "Radau", "LSODA"), budget=60000):
    """Integrate dy/dt = rhs(t, y, *args) from a to b. Returns the SciPy solution object."""
    last_err = None
    for method in methods:
        calls = [0]

        def f(t, y):
            calls[0] += 1
            if calls[0] > budget:
                raise _Budget()
            return rhs(t, y, *args)

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                sol = solve_ivp(f, (a, b), y0, method=method, t_eval=t_eval, rtol=rtol, atol=atol,
                                max_step=max_step)
            if sol.success and np.all(np.isfinite(sol.y)):
                return sol
            last_err = f"{method}: {sol.message}"
        except _Budget:
            last_err = f"{method}: exceeded {budget} function evaluations"
        except (ValueError, FloatingPointError, ZeroDivisionError) as e:
            last_err = f"{method}: {e!r}"
    raise RuntimeError("The ODE solver could not integrate this operating point (" + str(last_err) + "). "
                       "Try less extreme settings.")


def piecewise_integrate(rhs, y0, breaks, t_eval, args, rtol, atol,
                        methods=("BDF", "Radau", "LSODA"), n_sub=40):
    """Integrate segment by segment across discontinuities, ensuring state continuity at every break b."""
    ts, ys, y = [], [], y0
    for a, b in zip(breaks[:-1], breaks[1:]):
        te = t_eval[(t_eval >= a) & (t_eval <= b)]
        # Ensure solve_ivp evaluates at the segment end `b` so `sol.y[:, -1]` advances the next segment cleanly.
        if len(te) and te[-1] < b - 1e-15:
            te_run = np.append(te, b)
        elif len(te):
            te_run = te
        else:
            te_run = None
        sol = integrate(rhs, a, b, y, te_run, args, rtol, atol, (b - a) / n_sub, methods=methods)
        y = sol.y[:, -1]
        keep = np.ones(sol.t.size, bool) if not ts else sol.t > ts[-1][-1]
        if keep.any():
            ts.append(sol.t[keep])
            ys.append(sol.y[:, keep])
    return np.concatenate(ts), np.concatenate(ys, axis=1)
