"""
Combustion model: flame temperature and product-gas properties versus mixture ratio O/F.

ASSUMPTIONS
-----------
* Propellants burn instantly and completely to chemical equilibrium on injection
  (no ignition delay, no finite-rate kinetics, no droplet evaporation).
* T_flame, molar mass and gamma come from an adiabatic constant-pressure equilibrium
  table (core/combustion_data.py, generated with Cantera at 50 bar -- see tools/).
  The weak pressure dependence of the flame temperature is neglected.
* Once formed, the product gas is treated as a calorically perfect ideal gas with
  that gamma and molar mass (frozen composition through the nozzle).
* Liquid propellants are incompressible with constant properties.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from .gas import IdealGas
from .combustion_data import TABLES


@dataclass(frozen=True)
class Liquid:
    name: str
    rho: float      # kg/m^3
    cp: float       # J/(kg K)
    mu: float       # Pa s
    k: float        # W/(m K)
    T_tank: float   # K, storage temperature
    T_limit: float  # K, max allowable bulk temperature in cooling channels (boiling / coking)
    limit_reason: str = ""

    @property
    def Pr(self):
        return self.mu * self.cp / self.k


# Constant-property approximations (order-of-magnitude correct; real properties vary with T, p).
RP1 = Liquid("RP-1", 810.0, 2000.0, 7.5e-4, 0.11, 290.0, 560.0, "kerosene cokes (forms carbon deposits)")
LCH4 = Liquid("Liquid methane", 420.0, 3500.0, 1.1e-4, 0.18, 111.0, 500.0, "methane decomposition / excessive density loss")
LH2 = Liquid("Liquid hydrogen", 71.0, 14000.0, 1.3e-5, 0.10, 20.0, 400.0, "excessive density loss in channels")
LOX = Liquid("Liquid oxygen", 1141.0, 1700.0, 1.9e-4, 0.15, 90.0, 150.0, "boiling")


@dataclass(frozen=True)
class Propellant:
    name: str
    fuel: Liquid
    ox: Liquid
    of_grid: tuple
    T_grid: tuple
    M_grid: tuple
    g_grid: tuple

    @property
    def of_min(self):
        return self.of_grid[0]

    @property
    def of_max(self):
        return self.of_grid[-1]

    def clip(self, of):
        return float(min(max(of, self.of_min), self.of_max))

    def flame_temperature(self, of) -> float:
        return float(np.interp(self.clip(of), self.of_grid, self.T_grid))

    def products(self, of) -> IdealGas:
        """Product gas (calorically perfect) at mixture ratio `of`."""
        of = self.clip(of)
        g = float(np.interp(of, self.of_grid, self.g_grid))
        M = float(np.interp(of, self.of_grid, self.M_grid))
        return IdealGas(f"{self.name} products, O/F={of:.2f}", g, M, self.flame_temperature(of))

    def c_star(self, of) -> float:
        """Characteristic velocity c* = sqrt(R*T0)/Gamma  [m/s]."""
        gas = self.products(of)
        g = gas.gamma
        G = np.sqrt(g) * (2.0 / (g + 1.0)) ** ((g + 1.0) / (2.0 * (g - 1.0)))
        return float(np.sqrt(gas.R * self.flame_temperature(of)) / G)


def _make(name, fuel):
    rows = TABLES[name]
    return Propellant(name, fuel, LOX, *[tuple(r[i] for r in rows) for i in range(4)])


PROPELLANTS = {
    "LOX / RP-1 (kerosene)": _make("LOX / RP-1 (kerosene)", RP1),
    "LOX / Methane": _make("LOX / Methane", LCH4),
    "LOX / Hydrogen": _make("LOX / Hydrogen", LH2),
}
