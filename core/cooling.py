"""
Regenerative cooling jacket -- a steady-flow HEAT EXCHANGER wrapped around the
chamber and nozzle. Cold fuel enters a manifold at the nozzle exit, flows through
axial channels toward the injector (counter-flow to the hot gas), keeps the wall
alive, and arrives at the injector pre-heated.

Heat path at every axial station (1-D radial thermal resistances in series):

   hot gas --h_g--> gas-side wall --t/k--> coolant-side wall --h_c--> fuel
   q'' = (T_aw - T_cool) / (1/h_g + t_w/k_w + 1/h_c)            [W/m^2]

   h_g : Bartz correlation (peaks at the throat)
   T_aw: adiabatic-wall (recovery) temperature, r = Pr^(1/3)
   h_c : Dittus-Boelter, Nu = 0.023 Re^0.8 Pr^0.4, enhanced by the fin effect of the channel ribs
   Fuel energy balance marching from nozzle exit to injector:
        mdot_f * cp_f * dT_cool = q'' * dA

ASSUMPTIONS
-----------
* Quasi-steady wall: thin liner time constant rho*c*t^2/k ~ 10 ms << burn time.
* Gas-side Mach distribution for heat transfer is the ideal choked, shock-free one.
* Constant coolant properties; no boiling. Channel ribs treated as straight fins.
* After the valves shut, heat soak-back from residual gas into the wall is not modeled.
* Channels have constant width/height along the engine; all fuel passes through them.
* The small heat loss does not alter the nozzle gas dynamics (Q << mdot*h0).

FILM COOLING (optional)
-----------------------
A fraction F of the fuel is sprayed along the wall at the injector. It forms a cool layer
between the hot core and the wall, so the wall sees an effective recovery temperature
   T_aw,film = T_aw - eta_f(s) * (T_aw - T_film)
The film is fuel from the injector manifold; it is taken to be at the local coolant temperature
in the channels behind the wall (T_FILM = 300 K when there is no jacket). A perfect film
(eta_f = 1) therefore makes the wall adiabatic; it never drives heat back into the coolant.
with a film effectiveness that decays with wetted distance s from the injector as the film
mixes into the core:
   eta_f(s) = 1 / (1 + K_FILM * (s/D_t) / F^0.8)
This is a simplified entrainment-type correlation (same form as slot-film models, constant
tuned so a 5-10 % film gives eta_f ~ 0.3-0.45 at the throat of a typical chamber); use it for
trends, not design. The film fuel's cost is paid in the chamber (core/engine.py): it does not
burn, so the core runs leaner and the mixed chamber gas is cooler, which lowers c* and Isp.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
import numpy as np

from .gas import IdealGas
from .nozzle import NozzleGeometry, engine_contour, mach_from_area_ratio, T0_over_T, choked_mass_flux_parameter
from .combustion import Liquid

K_FILM = 0.05        # film decay constant (see module docstring)
T_FILM = 300.0       # K, effective temperature of the evaporated film layer


def film_effectiveness(x, r, throat_diameter, film_fraction):
    """eta_f at each station: 1 at the injector, decaying downstream; 0 with no film."""
    if film_fraction <= 0.0:
        return np.zeros_like(x)
    s = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(r)))])
    return 1.0 / (1.0 + K_FILM * (s / throat_diameter) / film_fraction ** 0.8)


# name: (thermal conductivity W/m-K, max service temperature K)
WALL_MATERIALS = {
    "Copper alloy (CuCrZr)": (320.0, 800.0),
    "Stainless steel 304": (20.0, 1100.0),
    "Inconel 718": (15.0, 1200.0),
}


@dataclass(frozen=True)
class CoolingJacket:
    n_channels: int = 100
    channel_width: float = 1.2e-3      # m
    channel_height: float = 2.5e-3     # m
    wall_thickness: float = 1.0e-3     # m (hot-gas liner)
    material: str = "Copper alloy (CuCrZr)"
    roughness: float = 5e-6            # m

    @property
    def k_wall(self):
        return WALL_MATERIALS[self.material][0]

    @property
    def T_wall_limit(self):
        return WALL_MATERIALS[self.material][1]

    @property
    def flow_area(self):
        return self.n_channels * self.channel_width * self.channel_height

    def fits(self, throat_diameter):
        """True if the channels (plus 0.5 mm ribs) fit around the throat circumference."""
        return self.n_channels * (self.channel_width + 5e-4) <= math.pi * (throat_diameter + 2 * self.wall_thickness)

    @property
    def d_hyd(self):
        w, h = self.channel_width, self.channel_height
        return 2.0 * w * h / (w + h)


@dataclass
class JacketSolution:
    x: np.ndarray           # m, axial stations (throat = 0)
    r: np.ndarray           # m, inner wall radius
    mach: np.ndarray
    T_aw: np.ndarray        # K adiabatic wall temperature
    h_g: np.ndarray         # W/m2K gas-side coefficient
    q: np.ndarray           # W/m2 heat flux
    T_wg: np.ndarray        # K gas-side wall temperature
    T_wc: np.ndarray        # K coolant-side wall temperature
    T_cool: np.ndarray      # K bulk coolant temperature at each station
    h_c: float              # W/m2K coolant-side coefficient
    Q_total: float          # W
    T_out: float            # K coolant temperature arriving at the injector
    dp: float               # Pa pressure drop
    velocity: float         # m/s coolant velocity
    Re: float


def chamber_length(geom: NozzleGeometry, chamber_volume: float) -> float:
    """Cylinder length that gives the requested chamber volume (capped for sanity)."""
    Ac = geom.At * geom.contraction_ratio
    Dc = geom.throat_diameter * math.sqrt(geom.contraction_ratio)
    return float(min(max(chamber_volume / Ac, 0.25 * Dc), 8.0 * Dc))


@lru_cache(maxsize=512)
def _stations(geom_key, chamber_len, n, g_round):
    """Contour + ideal (choked, shock-free) Mach number at each station. Cached per gamma."""
    geom = NozzleGeometry(*geom_key)
    x, r = engine_contour(geom, n, chamber_len)
    rt = geom.throat_diameter / 2
    M = [mach_from_area_ratio(max((ri / rt) ** 2, 1.0), g_round, supersonic=(xi > 0)) for xi, ri in zip(x, r)]
    x, r = np.array(x), np.array(r)
    # wetted area of each axial slice (frustum surface)
    ds = np.hypot(np.gradient(x), np.gradient(r))
    dA = 2.0 * np.pi * r * ds
    return x, r, np.array(M), dA


def _geom_key(geom: NozzleGeometry):
    return (geom.throat_diameter, geom.expansion_ratio, geom.contraction_ratio,
            geom.half_angle_div_deg, geom.half_angle_conv_deg)


def friction_factor(Re, rel_rough):
    """
    Darcy friction factor, continuous in Re (important for the ODE solver):
    the larger of laminar 64/Re and turbulent Haaland (evaluated at Re >= 2300).
    """
    if Re < 1e-9:
        return 0.0
    Rt = max(Re, 2300.0)
    turb = (-1.8 * math.log10((rel_rough / 3.7) ** 1.11 + 6.9 / Rt)) ** -2
    return max(64.0 / Re, turb)


def jacket_length(geom: NozzleGeometry, chamber_len: float, n=60) -> float:
    x, r, _, _ = _stations(_geom_key(geom), chamber_len, n, 1.2)
    return float(np.sum(np.hypot(np.diff(x), np.diff(r))))


def jacket_K(jacket: CoolingJacket, coolant: Liquid, length: float, mdot: float) -> float:
    """Flow resistance K [1/m^4] such that dp = K*mdot^2/(2*rho). Includes 1.5 velocity heads of manifold loss."""
    A = jacket.flow_area
    v = mdot / (coolant.rho * A)
    Re = coolant.rho * v * jacket.d_hyd / coolant.mu
    f = friction_factor(max(Re, 1.0), jacket.roughness / jacket.d_hyd)
    return (f * length / jacket.d_hyd + 1.5) / (A * A)


def solve_jacket(geom: NozzleGeometry, chamber_len: float, jacket: CoolingJacket, coolant: Liquid,
                 gas: IdealGas, p0: float, T0: float, mdot_cool: float, flowing: bool = True,
                 n: int = 60, cooled: bool = True, film_fraction: float = 0.0) -> JacketSolution:
    """
    Wall temperatures, heat flux and coolant heating along the engine.
    `flowing`: False when there is no hot-gas flow (heat transfer switched off).
    `cooled` : False = no jacket; the wall floats up to the adiabatic-wall temperature.
    `film_fraction`: share of the fuel injected as a wall film (lowers the effective T_aw).
    """
    g = gas.gamma
    x, r, M, dA = _stations(_geom_key(geom), chamber_len, n, round(g, 3))
    Dt = geom.throat_diameter
    Pr_g = 4.0 * g / (9.0 * g - 5.0)
    rec = Pr_g ** (1.0 / 3.0)
    fac = 1.0 + 0.5 * (g - 1.0) * M * M
    T_aw = T0 * (1.0 + rec * 0.5 * (g - 1.0) * M * M) / fac
    eta_f = film_effectiveness(x, r, geom.throat_diameter, film_fraction if flowing else 0.0)

    # ---- coolant side ----
    A_flow = jacket.flow_area
    v = mdot_cool / (coolant.rho * A_flow)
    Re = coolant.rho * v * jacket.d_hyd / coolant.mu
    if Re < 2300.0:
        Nu = 4.36
    else:
        Nu = 0.023 * Re ** 0.8 * coolant.Pr ** 0.4
    h_c = Nu * coolant.k / jacket.d_hyd
    length = float(np.sum(np.hypot(np.diff(x), np.diff(r))))
    dp = jacket_K(jacket, coolant, length, mdot_cool) * mdot_cool ** 2 / (2.0 * coolant.rho)

    T_cool = np.full_like(x, coolant.T_tank)
    q = np.zeros_like(x)
    h_g = np.zeros_like(x)
    T_wg = np.full_like(x, coolant.T_tank)
    T_wc = np.full_like(x, coolant.T_tank)

    if flowing and p0 > 0.0:
        # ---- gas side: Bartz ----
        mu_g = 1.184e-7 * gas.molar_mass ** 0.5 * T0 ** 0.6           # Pa s (Huzel & Huang)
        c_star = math.sqrt(T0) / choked_mass_flux_parameter(g, gas.R)   # = p0*At/mdot
        Rc = 0.75 * Dt                                                  # throat wall curvature radius
        bartz0 = (0.026 / Dt ** 0.2) * (mu_g ** 0.2 * gas.cp / Pr_g ** 0.6) \
            * (p0 / c_star) ** 0.8 * (Dt / Rc) ** 0.1
        area_term = ((Dt / 2) / r) ** 1.8                               # (At/A)^0.9

        if not cooled or mdot_cool <= 1e-9:
            # no heat sink (no jacket, or propellant flowing with no fuel in the channels, e.g. an
            # oxidizer-only flow): the wall reaches the recovery temperature. With the valves shut
            # `flowing` is False and this block is skipped (soak-back is not modeled).
            sig = 1.0 / ((0.5 * fac + 0.5) ** 0.68 * fac ** 0.12)
            h_g = bartz0 * area_term * sig
            T_aw = T_aw - eta_f * np.maximum(T_aw - T_FILM, 0.0)
            T_wg = T_aw.copy(); T_wc = T_aw.copy()
        else:
            Tc = coolant.T_tank
            mcp = mdot_cool * coolant.cp
            R_wall = jacket.wall_thickness / jacket.k_wall
            # Channel ribs act as fins: coolant-side conductance per unit hot-wall area
            #   h_c,eff = h_c * (w + 2*eta_fin*h) / pitch,   eta_fin = tanh(mL)/(mL)
            pitch = 2.0 * np.pi * (r + jacket.wall_thickness) / jacket.n_channels
            rib = np.maximum(pitch - jacket.channel_width, 1e-4)
            mL = np.sqrt(2.0 * h_c / (jacket.k_wall * rib)) * jacket.channel_height
            eta_fin = np.tanh(mL) / np.maximum(mL, 1e-9)
            h_c_eff = h_c * (jacket.channel_width + 2.0 * eta_fin * jacket.channel_height) / pitch
            for i in range(len(x) - 1, -1, -1):      # march from nozzle exit to injector
                T_aw[i] -= eta_f[i] * max(T_aw[i] - Tc, 0.0)     # film at the local coolant temperature
                Twg = 0.5 * (T_aw[i] + Tc)
                for _ in range(4):                   # fixed point on the Bartz property correction
                    sig = 1.0 / ((0.5 * max(Twg, 1.0) / T0 * fac[i] + 0.5) ** 0.68 * fac[i] ** 0.12)
                    hg = bartz0 * area_term[i] * sig
                    qi = (T_aw[i] - Tc) / (1.0 / hg + R_wall + 1.0 / h_c_eff[i])
                    Twg = T_aw[i] - qi / hg
                h_g[i], q[i], T_wg[i] = hg, qi, Twg
                T_wc[i] = Twg - qi * R_wall
                T_cool[i] = Tc
                # Exact solution across the slice for a constant T_aw and overall conductance U:
                #   mcp dT/dA = U (T_aw - T)  ->  T_next = T_aw - (T_aw - T) exp(-U dA / mcp)
                # Bounded between T and T_aw for any coolant flow (an explicit Euler step overshoots
                # and oscillates when U dA / mcp > 1, i.e. at very low coolant flow).
                U = 1.0 / (1.0 / hg + R_wall + 1.0 / h_c_eff[i])
                Tc = T_aw[i] - (T_aw[i] - Tc) * math.exp(-U * dA[i] / mcp)
            T_out = Tc
            Q_total = mcp * (T_out - coolant.T_tank)      # heat absorbed = fuel enthalpy rise, exactly
            return JacketSolution(x, r, M, T_aw, h_g, q, T_wg, T_wc, T_cool, h_c,
                                  float(Q_total), float(T_out), float(dp), v, Re)

    return JacketSolution(x, r, M, T_aw, h_g, q, T_wg, T_wc, T_cool, h_c, 0.0,
                          coolant.T_tank, float(dp), v, Re)
