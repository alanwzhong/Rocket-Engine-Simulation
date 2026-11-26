"""
Working-fluid property models.

ASSUMPTIONS
-----------
* Calorically perfect ideal gas: p = rho*R*T, constant cp, cv, gamma.
* For "hot-fire" presets the combustion products are treated as a single
  frozen-composition gas with representative gamma and molar mass
  (no dissociation / shifting equilibrium). Values are approximate and
  should be cited/justified in the report (e.g. from NASA CEA runs).
"""
from __future__ import annotations
from dataclasses import dataclass

R_UNIVERSAL = 8314.462618   # J/(kmol*K)
G0 = 9.80665                # m/s^2, standard gravity (for Isp)


@dataclass(frozen=True)
class IdealGas:
    name: str
    gamma: float            # cp/cv [-]
    molar_mass: float       # kg/kmol
    T_typical: float = 300  # typical feed / flame temperature for the preset [K]

    @property
    def R(self) -> float:
        """Specific gas constant [J/(kg*K)]."""
        return R_UNIVERSAL / self.molar_mass

    @property
    def cp(self) -> float:
        return self.gamma * self.R / (self.gamma - 1.0)

    @property
    def cv(self) -> float:
        return self.R / (self.gamma - 1.0)

    def h(self, T: float) -> float:
        """Specific enthalpy relative to 0 K [J/kg]."""
        return self.cp * T

    def u(self, T: float) -> float:
        """Specific internal energy relative to 0 K [J/kg]."""
        return self.cv * T

    def sound_speed(self, T: float) -> float:
        return (self.gamma * self.R * T) ** 0.5


# Presets -- approximate, frozen-flow values. TODO: replace with CEA-backed numbers.
GASES = {
    "Nitrogen (cold gas)":        IdealGas("Nitrogen (cold gas)", 1.40, 28.013, 300.0),
    "Air (cold gas)":             IdealGas("Air (cold gas)", 1.40, 28.97, 300.0),
    "Helium (cold gas)":          IdealGas("Helium (cold gas)", 1.667, 4.003, 300.0),
    "LOX/RP-1 products (approx)": IdealGas("LOX/RP-1 products (approx)", 1.22, 23.0, 3500.0),
    "LOX/LH2 products (approx)":  IdealGas("LOX/LH2 products (approx)", 1.20, 13.5, 3300.0),
}
