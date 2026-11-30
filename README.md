# Rocket Engine Virtual Thermodynamics Lab (AME 310)

[![tests](https://github.com/alanwzhong/Rocket-Nozzle-Simulation/actions/workflows/tests.yml/badge.svg)](https://github.com/alanwzhong/Rocket-Nozzle-Simulation/actions/workflows/tests.yml)

An interactive Streamlit simulator of a liquid rocket engine with a 3-D animated view.
It falls under **Part F: combination of SSSF and transient systems**.

<p align="center">
  <img src="docs/images/engine-3d.png" alt="3-D cutaway of the full LOX/methane engine: tanks, pumps, mixing valves, regeneratively cooled chamber and nozzle coloured by Mach number, and the exhaust plume" width="420">
</p>
<p align="center"><em>Full Engine Lab, 3-D view: the gas is coloured by Mach number, the wall and cooling channels by
temperature, and the moving dots trace the propellant, coolant and gas flow.</em></p>

Two labs share the same physics core:

* **Basic Lab** — chamber + converging–diverging nozzle (pump-fed hot gas or cold-gas blowdown tank).
* **Full Engine Lab** — every component from tank to exhaust:

```
fuel tank → fuel pump → fuel mixing valve → COOLING JACKET → injector ┐
                                                                       ├→ CHAMBER → NOZZLE
LOX  tank → LOX  pump → LOX  mixing valve ─────────────────→ injector ┘
```

| Component | Type | Model |
|---|---|---|
| Propellant tanks | Transient CV | liquid mass depletes |
| Pumps | SSSF | incompressible, W = ṁΔp/(ρη) |
| Turbine (optional) | SSSF | gas-generator or expander cycle; power balance w = η_t·c_p·T_in·[1 − PR^(−(γ−1)/γ)] |
| Mixing valves | SSSF | orifice; openings set mixture ratio O/F and throttle |
| Cooling jacket | SSSF heat exchanger | Bartz gas side → wall conduction → Dittus–Boelter coolant side (with rib fin effect), Darcy pressure drop; optional film cooling |
| Injector | SSSF | orifice |
| Combustion chamber | Transient CV | mass of fuel/oxidizer products + internal energy ODEs; flame temperature, γ, molar mass from an equilibrium table vs O/F |
| C-D nozzle | SSSF (quasi-steady) | isentropic + normal shock; all flow regimes; conical divergence loss; thrust, Isp |
| Atmosphere | — | U.S. Standard Atmosphere 1976; fixed altitude or a climb during the burn |

## Run
```bash
python3 -m venv .venv && source .venv/bin/activate   # optional, recommended
pip install -r requirements.txt
streamlit run app.py
python -m pytest -q          # physics, conservation and UI smoke tests
```
Works on Python 3.9 and newer. GitHub Actions runs the tests on Python 3.9 and 3.12 for every push and pull request.

## Using it
* **3-D view:** drag to rotate, scroll to zoom. *Play from start* runs the whole burn; *Resume* continues from the
  slider; the slider scrubs. Frames are spaced by activity, so start-up and shutdown play in slow motion.
  Moving dots show where propellant, coolant and gas are flowing.
* **Mission Mode:** pick a mission, set the unlocked sidebar sliders, press *Attempt mission*. A table shows each
  objective with the requirement, what your engine did, and ✅/❌. The score counts only when every objective is met;
  your best score per mission is kept for the session.
* **Investigations Lab:** the five report investigations (mixture ratio, regenerative cooling vs bare wall,
  channel count/height, expansion ratio vs altitude, L* vs start-up time), each with plots, a written
  interpretation, and CSV/JSON downloads. Same numbers as `tools/run_investigations.py`.
* **Validation & Benchmarks:** textbook γ = 1.4 gas-dynamics tables, NASA CEA points and the 1976 standard
  atmosphere with relative errors; a conservation suite over 15 engines; a live solver-tolerance study.
* **Mid-burn valve event:** in the Full Engine sidebar, throttle both mixing valves part-way through the burn and
  watch the chamber go through a second transient to a new operating point.
* **Sweep Mode:** vary one Full Engine input (mixing valves, pump pressures, expansion ratio, throat, nozzle angle,
  L*, cooling channels, wall thickness, film fraction, altitude, turbine pressure ratio) and plot how Isp, thrust,
  wall temperature, pump power and more respond. Tick *transient* to add start-up rise time and total impulse.
* **Power cycle:** in the Full Engine sidebar, pick *Gas generator* or *Expander* to see what it takes to drive the
  pumps. The run shows the turbine power against the pump power and, for a gas generator, the lower system Isp.
* **Climb:** pick *Climb during the burn* under *Ambient* to fly from one altitude to another. One run then shows the
  nozzle going from over-expanded through ideally expanded to under-expanded.
* **Data export:** every run has *Download this run's data (CSV)* at the bottom (full time history plus summary).
  Sweep and Comparison tables download as CSV too. In Mission Mode, *Save for comparison* stores each attempt so
  a failing and a passing attempt can be compared side by side.
* Simulations are cached, so going back to settings you already ran is instant.

## Layout (thermo model kept separate from the UI)
```
core/                 THE ENGINE: no Streamlit imports in here
  gas.py                ideal-gas property model + basic-lab gas presets (from the equilibrium table)
  combustion.py         propellant combinations; flame T, γ, M vs O/F; liquid properties
  combustion_data.py    equilibrium table (generated by tools/generate_combustion_table.py)
  nozzle.py             isentropic/normal-shock relations, regime solver, thrust/Isp, contour, axial profiles
  flow_devices.py       gas valve, liquid orifices, pump
  turbopump.py          turbine power balance: gas-generator and expander cycles
  cooling.py            regenerative cooling jacket (heat exchanger) + film cooling
  atmosphere.py         U.S. Standard Atmosphere 1976 and the climbing-burn altitude profile
  transient.py          basic lab: chamber + gas tank ODEs
  engine.py             full engine: feed network + chamber ODEs + steady operating point
  numerics.py           robust stiff-ODE integration (BDF / Radau / LSODA ladder)
  validation.py         mass/energy balances, analytical comparisons, reference benchmarks, solver-tolerance studies
  performance.py        run-level metrics for Comparison Mode: jet kinetic energy, conversion efficiency, pump work
  sweep.py              one-parameter sweeps of the steady operating point (optionally with transients)
  investigations.py     the five report investigations (shared by the app, the tool and the tests)
  export.py             run histories / summaries as tables and CSV
game/
  missions.py           six missions: objective checklist (required vs achieved), engineering-based score, tips,
                        and a known solution per mission that the tests replay
viz/
  scene3d.py            3-D animated cutaway engine (Mach, wall temperature, coolant temperature, plume, tank levels)
  plots.py              time histories, wall/jacket profiles, O/F map, energy bars, comparisons, climb, power, sweeps
  diagram.py            block schematic (transient CVs dashed, SSSF devices solid)
app.py                THE LAB: menu, Basic Lab, Full Engine Lab, Missions, Sweeps, Investigations, Comparison,
                      Validation & Benchmarks, Assumptions
tools/                combustion-table generator (needs `pip install cantera`) and report-data script
                      (`python tools/run_investigations.py results.json`); neither is needed to run the app
tests/                pytest checks against textbook tables, CEA reference points and conservation laws,
                      plus Streamlit UI smoke tests
docs/images/          screenshots for this README
```

## Key equations
Chamber (uniform state, fixed V):
  dm_ox/dt = ṁ_ox − ṁ_noz·m_ox/m,  dm_f/dt = ṁ_f − ṁ_noz·m_f/m,  dU/dt = ṁ_in·c_p·T_flame(O/F) − ṁ_noz·c_p·T
Feed lines: Δp = K·ṁ²/(2ρ), K = Σ 1/(C_dA)² (+ jacket friction)
Choked nozzle: ṁ = p0·At/c*,  Thrust: F = λ·ṁ·Ve + (pe − pa)·Ae,  λ = (1 + cos α)/2,  Isp = F/(ṁ g0)
Jacket: q″ = (T_aw − T_cool)/(1/h_g + t/k + 1/h_c),  ṁ_f·c_p·dT_cool = q″·dA
Film cooling: T_aw,eff = T_aw − η_f·(T_aw − T_film),  η_f = 1/(1 + 0.05·(s/D_t)/F^0.8)
Turbine: Ẇ_t = η_t·ṁ_t·c_p·T_in·[1 − PR^(−(γ−1)/γ)];  gas generator sized so η_m·Ẇ_t = Ẇ_pumps;  Isp_sys = F/((ṁ + ṁ_gg) g0)
Atmosphere: p(h) layer by layer, p = p_b·[1 + a(h − h_b)/T_b]^(−g0/(R·a))  (isothermal layers: exponential)

Regenerative cooling energy bookkeeping: the heat the wall removes from the gas is carried back into the chamber
by the fuel, so it cancels in the chamber energy balance. Cooling costs pressure drop (pump power), not energy.

## Validation wired into the app and tests
* Area–Mach, normal-shock and critical-back-pressure values vs. γ = 1.4 tables
* Flame temperatures / c* vs. NASA CEA reference points
* Nozzle SSSF energy (h0 = he + Ve²/2) and mass (ṁ_throat = ρe·Ve·Ae) in every regime
* Tanks + chamber + exhaust (+ gas generator) mass conservation; chamber energy balance
* Standard-atmosphere pressures and temperatures vs. the 1976 tables
* Divergence loss changes only the momentum thrust (λ = 0.983 at 15°); mass flow and exit state unchanged
* Gas generator: η_m × turbine power = pump power at every instant; expander: no jacket heat, no turbine power
* Full Engine first law over the whole run: ΔU = ΣH_in − ΣH_out to ~1e-15
* Mid-burn throttle: the chamber settles to the algebraic steady point at the new valve opening
* Solver sensitivity: impulse, p_c and propellant used change < 0.1% between rtol 1e-5 and 1e-9
* Film cooling lowers the wall temperature monotonically and costs Isp
* Climbing burn passes through over-, ideally and under-expanded flow with mass and energy still conserved
* Jacket: wall heat = fuel enthalpy rise
* Steady p_c: ODE result vs. algebraic flow balance, and p_c·At = ṁ·c*
* Total impulse insensitive to solver tolerance (basic lab)
* Every mission fails at the default settings and passes with a known solution

## Known simplifications worth stating in the report
* Bartz over-predicts throat heat flux (often by tens of percent) and there is no soot layer, so LOX/RP-1 with a
  copper wall overheats at ~40 bar unless you add film cooling.
* Film cooling uses a simplified decay correlation and treats the film as unburnt inert vapour in a well-mixed
  chamber. It is good for trends (wall temperature vs Isp cost), not for sizing a real film.
* Constant liquid properties (real methane/hydrogen in the channels are supercritical with strongly varying properties).
* Frozen-composition nozzle flow with chamber γ shifts the best-Isp mixture ratio fuel-rich of the shifting-equilibrium value.
* Turbopump: steady power balance only (no shaft inertia or speed). Pump pressures stay as set; the model reports
  whether the turbine could sustain them. Drive-gas properties are representative values; GG exhaust thrust is neglected.
* A climb is a prescribed, time-compressed altitude profile with no vehicle dynamics.

## Suggested next steps
1. Shaft dynamics: turbine speed as a state, so pump pressures follow the power balance instead of being set.
2. Vehicle trajectory: integrate the vehicle's mass, velocity and altitude so the climb comes from the thrust itself.
3. Variable channel geometry along the nozzle (narrower channels at the throat, where the heat flux peaks).
4. Temperature-dependent coolant properties (supercritical methane and hydrogen).
