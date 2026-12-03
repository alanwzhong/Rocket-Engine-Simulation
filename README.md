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
| Pumps | SSSF | incompressible, $\dot{W} = \dot{m}\,\Delta p / (\rho \eta)$ |
| Turbine (optional) | SSSF | gas-generator or expander cycle; power balance $w_t = \eta_t c_p T_{\mathrm{in}} \left[1 - \mathrm{PR}^{-(\gamma - 1)/\gamma}\right]$ |
| Mixing valves | SSSF | orifice; openings set mixture ratio $O/F$ and throttle |
| Cooling jacket | SSSF heat exchanger | Bartz gas side $\to$ wall conduction $\to$ Dittus–Boelter coolant side (with rib fin effect), Darcy pressure drop; optional film cooling |
| Injector | SSSF | orifice |
| Combustion chamber | Transient CV | mass of fuel/oxidizer products + internal energy ODEs; flame temperature $T_{\mathrm{flame}}$, $\gamma$, molar mass $M$ from an equilibrium table vs. $O/F$ |
| C-D nozzle | SSSF (quasi-steady) | isentropic + normal shock; all flow regimes; conical divergence loss; thrust $F$, specific impulse $I_{\mathrm{sp}}$ |
| Atmosphere | — | U.S. Standard Atmosphere 1976; fixed altitude or a climb during the burn |

## Run
First time only, from the repository folder (creates a `.venv` virtual environment and installs the packages):

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Start the app (it opens in your browser at http://localhost:8501; stop it with Ctrl+C):

```bash
.venv/bin/streamlit run app.py
```

Run the tests (physics, conservation and UI smoke tests):

```bash
.venv/bin/python -m pytest -q
```

On Windows, use `.venv\Scripts\` in place of `.venv/bin/`. If you have activated the environment
(`source .venv/bin/activate`), plain `streamlit run app.py` and `python -m pytest -q` work too.

Works on Python 3.9 and newer with Streamlit 1.41 to 1.50. `requirements.txt` caps Streamlit below 1.51 so a
deployed copy (for example on Streamlit Community Cloud) runs the same version as a local install and looks the same:
newer releases restyle the theme and widgets. GitHub Actions runs the tests on Python 3.9 and 3.12 for every push and
pull request, plus one job pinned to the oldest supported Streamlit.

## Using it
* **Navigation:** a left rail with line icons (Home · Mission Mode · Investigations · Achievements · Full Engine
  Lab · Basic Lab · Engine Explorer · Sweep · Compare runs · Validation · Assumptions). A bar at the top of every
  page shows the latest run's thrust, Isp and chamber pressure, plus four panels: **Saved** runs (remove them or
  jump to Comparison), **Missions** (status of every chapter by tier), **Quiz** (score per investigation) and
  **Badges** (latest achievements).
* **Engine Explorer:** one part of the engine at a time (tanks, pumps, valves & injector, cooling jacket, chamber,
  nozzle, turbopump, exhaust & atmosphere): what it does, whether it is a transient control volume or a steady-flow
  device, its governing equations, its assumptions, where to change it, and live values plus a chart from your
  latest run (or the default engine). The flow diagram highlights the selected part.
* **Assumptions & equations:** one card per component with its equations shown large.
* **Controls live on the page.** Each lab has a tabbed control panel (propellant & pumps, valves, chamber & nozzle,
  cooling, turbopump, flight & timing, advanced). A **live preview** under it shows where the engine will settle
  (thrust, Isp, chamber pressure, wall and fuel temperatures against their limits) as you move any slider; the big
  button then runs the full start-up → burn → shutdown simulation. The sidebar is only for navigation and progress.
* **Results come in tabs:** 3-D view · over time (one chart per quantity, each with a *what to look for* line) ·
  inspect an instant · energy & power · steady vs transient · mixture map · data & checks.
* **3-D view:** drag to rotate, scroll to zoom. *Play from start* runs the whole burn; *Resume* continues from the
  slider; the slider scrubs. Frames are spaced by activity, so start-up and shutdown play in slow motion.
  Moving dots show where propellant, coolant and gas are flowing.
* **Mission Mode: a story campaign.** You join a (fictional) NASA engine program as a junior propulsion engineer and
  work through nine chapters, from the first test-stand firing to the flight engine, in five difficulty tiers:
  **Easy → Hard → Extreme → Expert → Impossible**. Each chapter opens with a briefing from a character, lists its
  objectives up front, and unlocks the next chapter when cleared (scores are engineering-based: efficiency vs the
  best achievable, margins, pump power). Expert and Impossible chapters need several coordinated changes; the tests
  prove each one fails with any single fix and passes with a known solution. *Instructor mode* unlocks every
  chapter for demos and grading. The sidebar tracks your rank and total score.
* **Achievements (🏅 page + sidebar).** 31 badges in four groups. *Engineering feats* (Mach 3 exhaust, perfect
  expansion, a shock inside the nozzle, 300 s in vacuum, 50 kN, a 5 ms start-up, closing the expander cycle,
  a bare-wall meltdown…) are checked on every simulation, so they can be earned in **Free Play or Mission Mode**.
  *Mission Mode* badges for clearing each tier, first-try clears and 99+ scores; *Investigations* badges for the
  quizzes; *Lab life* badges for running and saving simulations. Each unlock pops up a notification; the
  Achievements page shows unlocked badges in colour (with when and where you earned them) and locked ones greyed
  out with a hint. All checks use the simulation's own numbers ([game/achievements.py](game/achievements.py)).
* **Investigations Lab: chart-reading quizzes.** Five experiments (mixture ratio $O/F$, regenerative cooling vs.
  bare wall, channel count/height, expansion ratio $\varepsilon$ vs. altitude, $L^*$ vs. start-up time). Under each
  chart: a ⭐ "what is the major finding?" question (double points) and follow-up questions about the charts. Your
  first answer counts and each answer explains itself; you can peek at the full written interpretation at any time,
  and it opens automatically when the quiz is done. Questions are generated from the data, so the right answer always
  matches the chart. CSV/JSON downloads give the same numbers as `tools/run_investigations.py`.
* **Validation & Benchmarks:** textbook $\gamma = 1.4$ gas-dynamics tables, NASA CEA points and the 1976 standard
  atmosphere with relative errors; a conservation suite over 15 engines; a live solver-tolerance study.
* **Mid-burn valve event:** in the Full Engine *Valves* tab, throttle both mixing valves part-way through the burn and
  watch the chamber go through a second transient to a new operating point.
* **Sweep Mode:** vary one Full Engine input (mixing valves, pump pressures, expansion ratio $\varepsilon$, throat diameter $d_t$, nozzle half-angle $\alpha$,
  $L^*$, cooling channels, wall thickness, film fraction $F$, altitude $h$, turbine pressure ratio $\mathrm{PR}$) and plot how $I_{\mathrm{sp}}$, thrust,
  wall temperature, pump power and more respond. Tick *transient* to add start-up rise time and total impulse.
* **Power cycle:** in the Full Engine *Turbopump* tab, pick *Gas generator* or *Expander* to see what it takes to drive the
  pumps. The run shows the turbine power against the pump power and, for a gas generator, the lower system $I_{\mathrm{sp}}$.
* **Climb:** pick *Climb during the burn* under *Ambient* to fly from one altitude to another. One run then shows the
  nozzle going from over-expanded through ideally expanded to under-expanded.
* **Data export:** every run's *Data & checks* tab has CSV downloads (full time history plus summary).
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
  missions.py           nine missions: objective checklist (required vs achieved), engineering-based score, tips,
                        and a known solution per mission that the tests replay
  campaign.py           the Mission Mode storyline: tiers, chapters, characters, unlock order
  quiz.py               Investigations Lab quizzes, generated from each investigation's data
  achievements.py       badges checked on every run (Free Play or missions) and on campaign/quiz progress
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

**Chamber** (uniform state, fixed volume $V$):

$$
\frac{dm_{\mathrm{ox}}}{dt} = \dot{m}_{\mathrm{ox}} - \dot{m}_{\mathrm{noz}} \frac{m_{\mathrm{ox}}}{m}, \qquad
\frac{dm_f}{dt} = \dot{m}_f - \dot{m}_{\mathrm{noz}} \frac{m_f}{m}, \qquad
\frac{dU}{dt} = \dot{m}_{\mathrm{in}}\,c_p\,T_{\mathrm{flame}}(O/F) - \dot{m}_{\mathrm{noz}}\,c_p\,T
$$

**Feed lines:**

$$
\Delta p = \frac{K\,\dot{m}^2}{2\rho}, \qquad K = \sum \frac{1}{(C_d A)^2} \quad (+\text{ jacket friction})
$$

**Choked nozzle & thrust:**

$$
\dot{m} = \frac{p_0 A_t}{c^*}, \qquad F = \lambda\,\dot{m}\,V_e + (p_e - p_a)\,A_e, \qquad \lambda = \frac{1 + \cos\alpha}{2}, \qquad I_{\mathrm{sp}} = \frac{F}{\dot{m}\,g_0}
$$

**Cooling jacket:**

$$
q'' = \frac{T_{\mathrm{aw}} - T_{\mathrm{cool}}}{\dfrac{1}{h_g} + \dfrac{t}{k} + \dfrac{1}{h_c}}, \qquad \dot{m}_f\,c_p\,dT_{\mathrm{cool}} = q''\,dA
$$

**Film cooling:**

$$
T_{\mathrm{aw,eff}} = T_{\mathrm{aw}} - \eta_f\,(T_{\mathrm{aw}} - T_{\mathrm{film}}), \qquad \eta_f = \frac{1}{1 + 0.05\,(s / D_t)\,F^{-0.8}}
$$

**Turbine** (gas generator sized for shaft power balance):

$$
\dot{W}_t = \eta_t\,\dot{m}_t\,c_p\,T_{\mathrm{in}}\left[1 - \mathrm{PR}^{-(\gamma - 1)/\gamma}\right], \qquad \eta_m \dot{W}_t = \dot{W}_{\mathrm{pumps}}, \qquad I_{\mathrm{sp,sys}} = \frac{F}{(\dot{m} + \dot{m}_{\mathrm{gg}})\,g_0}
$$

**Atmosphere** (layer by layer):

$$
p(h) = p_b \left[1 + \frac{a\,(h - h_b)}{T_b}\right]^{-g_0 / (R\,a)} \qquad \left(\text{isothermal layers: } p(h) = p_b \exp\!\left[-\frac{g_0\,(h - h_b)}{R\,T_b}\right]\right)
$$

Regenerative cooling energy bookkeeping: the heat the wall removes from the gas is carried back into the chamber
by the fuel, so it cancels in the chamber energy balance. Cooling costs pressure drop (pump power), not energy.

## Validation wired into the app and tests
* Area–Mach, normal-shock and critical-back-pressure values vs. $\gamma = 1.4$ tables
* Flame temperatures / $c^*$ vs. NASA CEA reference points
* Nozzle SSSF energy ($h_0 = h_e + V_e^2/2$) and mass ($\dot{m}_{\mathrm{throat}} = \rho_e V_e A_e$) in every regime
* Tanks + chamber + exhaust (+ gas generator) mass conservation; chamber energy balance
* Standard-atmosphere pressures and temperatures vs. the 1976 tables
* Divergence loss changes only the momentum thrust ($\lambda = 0.983$ at $\alpha = 15^\circ$); mass flow and exit state unchanged
* Gas generator: $\eta_m \times \text{turbine power} = \text{pump power}$ at every instant; expander: no jacket heat, no turbine power
* Full Engine first law over the whole run: $\Delta U = \sum H_{\mathrm{in}} - \sum H_{\mathrm{out}}$ to $\sim 10^{-15}$
* Mid-burn throttle: the chamber settles to the algebraic steady point at the new valve opening
* Solver sensitivity: total impulse, $p_c$ and propellant used change $< 0.1\%$ between $\mathrm{rtol} = 10^{-5}$ and $10^{-9}$
* Film cooling lowers the wall temperature monotonically and costs $I_{\mathrm{sp}}$
* Climbing burn passes through over-, ideally and under-expanded flow with mass and energy still conserved
* Jacket: wall heat = fuel enthalpy rise
* Steady $p_c$: ODE result vs. algebraic flow balance, and $p_c A_t = \dot{m} c^*$
* Total impulse insensitive to solver tolerance (basic lab)
* Every mission fails at the default settings and passes with a known solution

## Known simplifications worth stating in the report
* Bartz over-predicts throat heat flux (often by tens of percent) and there is no soot layer, so LOX/RP-1 with a
  copper wall overheats at $\sim 40\text{ bar}$ unless you add film cooling.
* Film cooling uses a simplified decay correlation and treats the film as unburnt inert vapour in a well-mixed
  chamber. It is good for trends (wall temperature vs. $I_{\mathrm{sp}}$ cost), not for sizing a real film.
* Constant liquid properties (real methane/hydrogen in the channels are supercritical with strongly varying properties).
* Frozen-composition nozzle flow with chamber $\gamma$ shifts the best-$I_{\mathrm{sp}}$ mixture ratio fuel-rich of the shifting-equilibrium value.
* Turbopump: steady power balance only (no shaft inertia or speed). Pump pressures stay as set; the model reports
  whether the turbine could sustain them. Drive-gas properties are representative values; GG exhaust thrust is neglected.
* A climb is a prescribed, time-compressed altitude profile with no vehicle dynamics.

## Suggested next steps
1. Shaft dynamics: turbine speed as a state, so pump pressures follow the power balance instead of being set.
2. Vehicle trajectory: integrate the vehicle's mass, velocity and altitude so the climb comes from the thrust itself.
3. Variable channel geometry along the nozzle (narrower channels at the throat, where the heat flux peaks).
4. Temperature-dependent coolant properties (supercritical methane and hydrogen).
