"""
Converging-diverging (de Laval) nozzle -- the STEADY-STATE, STEADY-FLOW device.

Given chamber stagnation conditions (p0, T0) and back pressure pb, this module
finds the flow regime, exit state, mass flow, thrust and Isp using 1-D
quasi-steady isentropic flow, with a normal shock where required.

ASSUMPTIONS
-----------
* 1-D, steady, adiabatic, no shaft work, calorically perfect ideal gas.
* Isentropic everywhere except across a single normal shock.
* Chamber velocity negligible -> chamber static state = stagnation state.
* Conical diverging section: the exit flow leaves radially from a virtual apex, so only
  part of the jet momentum is axial. Momentum thrust is multiplied by the divergence
  factor lambda = (1 + cos a)/2 (a = diverging half-angle; 15 deg -> 0.983). The pressure
  thrust (pe - pa)*Ae acts on the exit plane and is not reduced. Mass flow, exit state and
  the energy balance are unaffected (the loss is a direction, not an energy, loss).
* Overexpanded flow separation is NOT modeled; it is only flagged
  (Summerfield criterion pe < ~0.4 pa).
"""
from __future__ import annotations
from dataclasses import dataclass, field
from functools import lru_cache
import math

from scipy.optimize import brentq

from .gas import IdealGas, G0


# --------------------------------------------------------------------------
# Isentropic & normal-shock relations
# --------------------------------------------------------------------------
def T0_over_T(M, g):
    return 1.0 + 0.5 * (g - 1.0) * M * M


def p0_over_p(M, g):
    return T0_over_T(M, g) ** (g / (g - 1.0))


def area_ratio(M, g):
    """A/A* as a function of Mach number."""
    return (1.0 / M) * ((2.0 / (g + 1.0)) * T0_over_T(M, g)) ** ((g + 1.0) / (2.0 * (g - 1.0)))


def mach_from_area_ratio(AR, g, supersonic: bool):
    """Invert A/A* -> M on the subsonic or supersonic branch."""
    if AR < 1.0 - 1e-12:
        raise ValueError(f"A/A* = {AR:.4f} < 1 is not physical")
    if AR - 1.0 < 1e-10:
        return 1.0
    f = lambda M: area_ratio(M, g) - AR
    return brentq(f, 1.0 + 1e-10, 100.0) if supersonic else brentq(f, 1e-10, 1.0 - 1e-10)


def shock_M2(M1, g):
    return math.sqrt((1.0 + 0.5 * (g - 1.0) * M1**2) / (g * M1**2 - 0.5 * (g - 1.0)))


def shock_p2_p1(M1, g):
    return 1.0 + 2.0 * g / (g + 1.0) * (M1**2 - 1.0)


def shock_p02_p01(M1, g):
    a = ((g + 1.0) * M1**2 / (2.0 + (g - 1.0) * M1**2)) ** (g / (g - 1.0))
    b = ((g + 1.0) / (2.0 * g * M1**2 - (g - 1.0))) ** (1.0 / (g - 1.0))
    return a * b


def choked_mass_flux_parameter(g, R):
    """mdot = p0*A*/sqrt(T0) * this."""
    return math.sqrt(g / R) * (2.0 / (g + 1.0)) ** ((g + 1.0) / (2.0 * (g - 1.0)))


@lru_cache(maxsize=256)
def critical_back_pressure_ratios(eps, g):
    """
    Back-pressure ratios pb/p0 that bound the flow regimes for expansion ratio eps:
      r1: subsonic-isentropic exit with M=1 at throat (first choking)
      r2: normal shock sitting exactly at the exit plane
      r3: design (perfectly expanded) exit pressure
    """
    Me_sub = mach_from_area_ratio(eps, g, supersonic=False)
    Me_sup = mach_from_area_ratio(eps, g, supersonic=True)
    r1 = 1.0 / p0_over_p(Me_sub, g)
    r3 = 1.0 / p0_over_p(Me_sup, g)
    r2 = r3 * shock_p2_p1(Me_sup, g)
    return r1, r2, r3, Me_sub, Me_sup


# --------------------------------------------------------------------------
# Geometry & solution containers
# --------------------------------------------------------------------------
@dataclass
class NozzleGeometry:
    throat_diameter: float          # m
    expansion_ratio: float          # Ae/At [-]
    contraction_ratio: float = 4.0  # A_chamber/At, used for drawing only
    half_angle_div_deg: float = 15.0
    half_angle_conv_deg: float = 30.0
    divergence_loss: bool = True    # apply lambda = (1 + cos a)/2 to the momentum thrust

    @property
    def divergence_factor(self):
        """Fraction of the exit momentum that is axial for a conical nozzle (1 for a converging-only nozzle)."""
        if not self.divergence_loss or self.expansion_ratio <= 1.0 + 1e-9:
            return 1.0
        return 0.5 * (1.0 + math.cos(math.radians(self.half_angle_div_deg)))

    @property
    def At(self):
        return math.pi * self.throat_diameter**2 / 4.0

    @property
    def Ae(self):
        return self.At * self.expansion_ratio

    @property
    def exit_diameter(self):
        return self.throat_diameter * math.sqrt(self.expansion_ratio)


@dataclass
class NozzleSolution:
    regime: str
    choked: bool
    mdot: float = 0.0          # kg/s
    Me: float = 0.0
    pe: float = 0.0            # Pa
    Te: float = 0.0            # K
    Ve: float = 0.0            # m/s
    p0e: float = 0.0           # exit stagnation pressure (drops across shock)
    thrust: float = 0.0        # N
    isp: float = 0.0           # s
    cf: float = 0.0            # thrust coefficient F/(p0 At)
    shock_area_ratio: float | None = None   # A_shock/At if a shock is in the nozzle
    warnings: list = field(default_factory=list)


# --------------------------------------------------------------------------
# Solvers
# --------------------------------------------------------------------------
_LIN = 1e-3   # relative pressure difference below which near-zero flows are linearised


def nozzle_mass_flow(p0, T0, pb, gas: IdealGas, geom: NozzleGeometry):
    """Fast mass-flow-only evaluation (used inside the transient ODE RHS)."""
    if p0 <= pb or p0 <= 0.0:
        return 0.0          # assumption: no reverse flow into the chamber
    g, R = gas.gamma, gas.R
    r1, *_ = critical_back_pressure_ratios(geom.expansion_ratio, g)
    if pb / p0 <= r1:       # choked
        return p0 * geom.At / math.sqrt(T0) * choked_mass_flux_parameter(g, R)
    # unchoked: isentropic subsonic exit at pe = pb.
    # mdot ~ sqrt(p0 - pb) has an infinite slope at p0 = pb, which stalls ODE solvers, so the
    # last 0.1 % of pressure difference is replaced by a straight line through zero.
    # (The line must end inside the unchoked range, which is very narrow for large expansion ratios.)
    scale = 1.0
    lin = min(_LIN, 0.5 * (1.0 / r1 - 1.0))
    if p0 < pb * (1.0 + lin):
        scale = (p0 - pb) / (pb * lin)
        p0 = pb * (1.0 + lin)
    Me = math.sqrt(max(2.0 / (g - 1.0) * ((p0 / pb) ** ((g - 1.0) / g) - 1.0), 0.0))
    Te = T0 / T0_over_T(Me, g)
    return scale * (pb / (R * Te)) * Me * math.sqrt(g * R * Te) * geom.Ae


def solve_nozzle(p0, T0, pb, gas: IdealGas, geom: NozzleGeometry) -> NozzleSolution:
    """Full regime analysis of the C-D nozzle for given p0, T0 and back pressure pb."""
    g, R = gas.gamma, gas.R
    At, Ae, eps = geom.At, geom.Ae, geom.expansion_ratio

    if p0 <= pb or p0 <= 0.0:
        return NozzleSolution(regime="No flow", choked=False)

    r1, r2, r3, Me_sub, Me_sup = critical_back_pressure_ratios(eps, g)
    pr = pb / p0
    sol = NozzleSolution(regime="", choked=pr <= r1)
    mdot_choked = p0 * At / math.sqrt(T0) * choked_mass_flux_parameter(g, R)

    if pr > r1:
        # ---- Fully subsonic (venturi) ----
        Me = math.sqrt(max(2.0 / (g - 1.0) * ((1.0 / pr) ** ((g - 1.0) / g) - 1.0), 0.0))
        if Me < 1e-6:
            # p0 is only a rounding error above pb (e.g. chamber decaying after shutdown)
            return NozzleSolution(regime="No flow", choked=False)
        sol.regime = "Subsonic (unchoked)"
        sol.Me, sol.pe, sol.p0e = Me, pb, p0
        sol.Te = T0 / T0_over_T(Me, g)
        sol.Ve = Me * gas.sound_speed(sol.Te)
        sol.mdot = pb / (R * sol.Te) * sol.Ve * Ae
        sol.warnings.append("Throat not choked: nozzle acts as a venturi, no supersonic flow.")

    elif pr > r2:
        # ---- Normal shock inside the diverging section ----
        # Exit is subsonic with pe = pb. Mass conservation through the shock gives
        #   (pe/p0e) * (Ae/A*_2) = pb*Ae/(p0*At)   since p0e*A*_2 = p0*At.
        target = pr * eps
        f = lambda M: area_ratio(M, g) / p0_over_p(M, g) - target
        Me = brentq(f, 1e-8, 1.0 - 1e-10)
        p0e = pb * p0_over_p(Me, g)
        M1 = brentq(lambda M: shock_p02_p01(M, g) - p0e / p0, 1.0 + 1e-10, Me_sup + 1e-6)
        sol.regime = "Normal shock in nozzle"
        sol.shock_area_ratio = area_ratio(M1, g)
        sol.Me, sol.pe, sol.p0e = Me, pb, p0e
        sol.Te = T0 / T0_over_T(Me, g)
        sol.Ve = Me * gas.sound_speed(sol.Te)
        sol.mdot = mdot_choked
        sol.warnings.append(f"Normal shock at A/At = {sol.shock_area_ratio:.2f} (shock M1 = {M1:.2f}); "
                            "large stagnation-pressure loss.")
    else:
        # ---- Supersonic exit: over-, ideally, or under-expanded ----
        sol.Me = Me_sup
        sol.pe = r3 * p0
        sol.p0e = p0
        sol.Te = T0 / T0_over_T(Me_sup, g)
        sol.Ve = Me_sup * gas.sound_speed(sol.Te)
        sol.mdot = mdot_choked
        if abs(sol.pe - pb) <= 0.02 * max(pb, 1.0):
            sol.regime = "Ideally expanded"
        elif sol.pe < pb:
            sol.regime = "Over-expanded (oblique shocks outside)"
            if sol.pe < 0.4 * pb:
                sol.warnings.append("pe < 0.4*pa: real nozzle would likely separate "
                                    "(Summerfield criterion). Ideal model over-predicts losses here.")
        else:
            sol.regime = "Under-expanded (expansion fans outside)"

    sol.thrust = geom.divergence_factor * sol.mdot * sol.Ve + (sol.pe - pb) * Ae
    sol.isp = sol.thrust / (sol.mdot * G0) if sol.mdot > 0 else 0.0
    sol.cf = sol.thrust / (p0 * At)
    return sol


def engine_contour(geom: NozzleGeometry, n=300, chamber_length=0.0):
    """
    Inner wall contour x [m] (throat at 0, + downstream) and radius r [m]:
    optional cylindrical chamber -> converging cone -> sharp throat -> diverging cone.
    """
    rt = geom.throat_diameter / 2
    rc = rt * math.sqrt(geom.contraction_ratio)
    re = rt * math.sqrt(geom.expansion_ratio)
    Lc = (rc - rt) / math.tan(math.radians(geom.half_angle_conv_deg))
    Ld = (re - rt) / math.tan(math.radians(geom.half_angle_div_deg))
    Ld = max(Ld, 0.05 * rt)   # eps = 1 (converging-only nozzle): draw a short straight exit section
    x0 = -Lc - max(chamber_length, 0.0)
    xs, rs = [], []
    for i in range(n):
        x = x0 + (Ld - x0) * i / (n - 1)
        if x < -Lc:
            r = rc
        elif x < 0:
            r = rt + (rc - rt) * (-x / Lc)
        else:
            r = rt + (re - rt) * (x / Ld)
        xs.append(x); rs.append(r)
    return xs, rs


def nozzle_profile(p0, T0, pb, gas: IdealGas, geom: NozzleGeometry, n=300, chamber_length=0.0):
    """
    Axial distributions for plotting/animation.
    Returns dict of lists: x [m], r [m], A/At, M, p/p0, T/T0.
    """
    g = gas.gamma
    sol = solve_nozzle(p0, T0, pb, gas, geom)
    rt = geom.throat_diameter / 2
    xg, rg = engine_contour(geom, n, chamber_length)

    xs, rs, ARs, Ms, ps, Ts = [], [], [], [], [], []
    for x, r in zip(xg, rg):
        AR = (r / rt) ** 2
        p0_local = p0
        if sol.regime == "No flow":
            M = 0.0
        elif sol.regime.startswith("Subsonic"):
            A_star = geom.Ae / area_ratio(sol.Me, g)       # virtual throat > At
            M = mach_from_area_ratio(AR * geom.At / A_star, g, supersonic=False)
        elif x <= 0:
            M = mach_from_area_ratio(AR, g, supersonic=False)
        elif sol.shock_area_ratio is not None and AR > sol.shock_area_ratio:
            p0_local = sol.p0e
            A_star2 = geom.At * p0 / sol.p0e
            M = mach_from_area_ratio(AR * geom.At / A_star2, g, supersonic=False)
        else:
            M = mach_from_area_ratio(AR, g, supersonic=True)
        xs.append(x); rs.append(r); ARs.append(AR); Ms.append(M)
        ps.append(p0_local / p0 / p0_over_p(M, g))
        Ts.append(1.0 / T0_over_T(M, g))
    return {"x": xs, "r": rs, "A_At": ARs, "M": Ms, "p_p0": ps, "T_T0": Ts, "solution": sol}
