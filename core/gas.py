"""
Working-fluid property models.

ASSUMPTIONS
-----------
* Calorically perfect ideal gas: p = rho*R*T, constant cp, cv, gamma.
* For "hot-fire" presets the combustion products are treated as a single
  frozen-composition gas (no shifting equilibrium in the nozzle). Their flame
  temperature, molar mass and gamma are read from the same Cantera equilibrium
  table the Full Engine Lab uses (core/combustion_data.py, liquid reactants,
  50 bar, GRI-Mech 3.0 thermo; see tools/generate_combustion_table.py), at a
  typical operating mixture ratio. The table agrees with NASA CEA flame
  temperatures to within ~1 % (tests/test_physics.py).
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


def _products(table: str, of: float, label: str) -> IdealGas:
    """Frozen product gas at mixture ratio `of`, interpolated in the equilibrium table."""
    from .combustion_data import TABLES
    rows = TABLES[table]
    ofs = [r[0] for r in rows]
    if not ofs[0] <= of <= ofs[-1]:
        raise ValueError(f"O/F {of} outside the {table} table")
    i = max(j for j in range(len(ofs) - 1) if ofs[j] <= of)
    w = (of - ofs[i]) / (ofs[i + 1] - ofs[i])
    T, M, g = (rows[i][c] + w * (rows[i + 1][c] - rows[i][c]) for c in (1, 2, 3))
    return IdealGas(label, round(g, 4), round(M, 3), round(T, 1))


# Cold gases: exact ideal-gas constants. Hot-fire presets: equilibrium-table values (see module docstring).
RP1_PRODUCTS = "LOX/RP-1 products (O/F 2.4)"
LH2_PRODUCTS = "LOX/LH2 products (O/F 6.0)"
CH4_PRODUCTS = "LOX/CH4 products (O/F 3.4)"
GASES = {
    "Nitrogen (cold gas)": IdealGas("Nitrogen (cold gas)", 1.40, 28.013, 300.0),
    "Air (cold gas)":      IdealGas("Air (cold gas)", 1.40, 28.97, 300.0),
    "Helium (cold gas)":   IdealGas("Helium (cold gas)", 1.667, 4.003, 300.0),
    RP1_PRODUCTS: _products("LOX / RP-1 (kerosene)", 2.4, RP1_PRODUCTS),
    LH2_PRODUCTS: _products("LOX / Hydrogen", 6.0, LH2_PRODUCTS),
    CH4_PRODUCTS: _products("LOX / Methane", 3.4, CH4_PRODUCTS),
}
