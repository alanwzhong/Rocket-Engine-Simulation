# Orbital Frontier

[![tests](https://github.com/alanwzhong/Rocket-Nozzle-Simulation/actions/workflows/tests.yml/badge.svg)](https://github.com/alanwzhong/Rocket-Nozzle-Simulation/actions/workflows/tests.yml)

Orbital Frontier is a 3D space game. Start it with the [Streamlit run instructions](#run) below.
The default screen is the game menu. **Combustion lab** opens the 3D test stand. Select **Full simulator**
inside the test stand to open the original AME 310 simulator.

![Orbital Frontier rocket flying above Earth](viz/orbital/frontier.png)

## Play

1. Choose **Start campaign**. Drag each of the six part pictures onto the rocket or its highlighted slot.
   A blue preview shows where the part goes and turns green when you can release it. You can also tap to fit it.
   Drag the model to rotate it. Use the wheel or zoom buttons to inspect it.
2. Drag the engine up to the hull or select **Attach engine**. Open the **Mission map**, choose the Moon and launch.
   The **Atlas** shows the worlds in 3D and previews a schematic route to each one.
3. The pilot handles pitch, staging and steering by default. Adjust launch pitch to take over staging.
   Press **Stage** when it lights up. Use **Cockpit** or **Chase** to change the view.
4. In space, drag or use WASD to steer. **Pilot** toggles automatic steering. **Thrust** toggles engine power.
   Hold Space or **Boost** to use battery power for extra speed. Coast to cool down, recharge or repair a hot pump.
   Escape opens the pause menu.
5. Steer through turquoise gaps at Jupiter, Saturn, Earth, Uranus and Pluto. Use A/D, the arrow keys,
   onscreen buttons or a swipe. A collision lets you retry that crossing at normal or reduced speed.
6. Complete the field assignment where offered. Land on the Moon, drill on Mars, aim a Jupiter flyby,
   manage Neptune's power budget, reenter Earth's atmosphere and solve progressively harder problems.
   **Guided demonstration** shows a solution and counts toward completion. Manual runs can earn a precision star.
   Neptune and Earth include a briefing before launch. After arrival, practice distributing power or setting the
   entry angle without a timer. **Begin mission** carries those settings into the timed task. **Help** pauses
   the task and reopens the briefing.
7. Solve both science questions. Open a hint to see the relevant relationship.
   Equip your reward immediately or fit it later from **Upgrades**. Tap a fitted part to remove it.
8. Complete ten missions to unlock **Sandbox**. Fly with unlimited fuel or use **Course** to travel between
   13 destinations. **Explore** starts a local activity where available. Steer to leave orbit.

| Tier | Destinations | Concepts |
|---|---|---|
| Cadet | Moon and Mars | Oxidizer, acceleration, pressure thrust and mixture ratio |
| Pilot | Jupiter and Saturn | Gravity, pump efficiency, ring velocities and impulse |
| Specialist | Neptune and Earth | Solar flux, nozzle expansion, orbital period and specific impulse |
| Engineer | Mercury and Venus | Heat transfer, solar power, aerodynamic loading and pressure losses |
| Expert | Uranus and Pluto | Plane changes, power budgets, the rocket equation and reserves |

## Space agency

Open **Agency** in the assembly hangar.

- **Designs** lets you choose a body, paint and flag. Save up to 12 blueprints, duplicate one and compare its
  mass, balance, specific impulse and thrust-to-weight ratio with the original. A body purchase unlocks it permanently.
- **Research** spends credits and research points on steering, cooling, mass, tank capacity and fuel economy.
- **Contracts** adds satellite insertion, crew rescue, cargo docking and a lightweight launch challenge.
  Completing Jupiter opens a Europa ice survey. Completing Saturn opens a Titan drone flight.
  These are optional and leave the campaign sequence intact.
- **Logbook** replays sampled paths and telemetry from the last 20 completed campaign and contract flights.
  Earn one star for finishing, one for retaining 40% of transfer fuel and one for precision without damage or
  wrong answers. **Discoveries** records facts about explored worlds.

Builds, campaign progress, agency records and preferences save in this browser on this site. Use the same
host and port to return to a save. Players who finished the original five missions retain sandbox access.
**Settings** includes a reset option. In-flight position and unapplied experiments reset on reload.

## Run a combustion experiment

Open **Combustion lab** from the main menu or hangar. The stand starts with the current engine configuration.
Use **Cutaway** to pause the flow animation or trace the cooling jacket.

1. Select **Test fire** at sea level. The model solves ignition, steady operation and shutdown over 2.5 seconds.
   The graph shows thrust over time. The display also reports specific impulse, gas and wall temperatures,
   pressure, propellant flow, pump power and model warnings.
2. In **Conditions**, raise Earth altitude to 30 km and fire again. **Results** compares the two burns.
   The atmosphere model reaches vacuum at 86 km.
3. Hold altitude fixed and vary one parameter. Try a different propellant pair, change either valve opening,
   adjust the exit-to-throat area ratio or toggle regenerative cooling.
4. Open **Parts tray**. Drag an item onto the engine or its highlighted **Fitted** slot, or tap a part to install it.
   On a touch screen, drag by the icon or dotted handle. Tap a slot to filter the tray to matching parts.
5. Fit a different variant to replace one component, then fire again. Use the × on a slot to remove its part,
   **Undo** to revert the last hardware change, or **Restore stock** to clear all eight slots without changing
   altitude, propellants or valve openings.
6. Under **Conditions**, predict the next thrust change or pin a target. Try matching the thrust curve with a
   different setup. The root mean square difference must be within 2% of the reference peak.
7. For a troubleshooting challenge, select a fault under **Diagnostics** and choose **Load fault and test**.
   Edit the bench setup, test again and earn one research point the first time you solve each fault.
8. In **Results**, choose **Apply to rocket** to use the latest tested configuration. Finish assembly if needed.
   Changes to a custom engine require another test fire. **Agency** → **Designs** → **Stock engine** returns to the
   default engine with fitted campaign hardware.

The tray offers 24 parts across impellers, film manifolds, bell extensions, bearings, injector inserts,
chamber liners, coolant channels and valve sets. Nineteen parts are available immediately. Complete the Moon,
Jupiter, Neptune, Mercury and Uranus missions to unlock the remaining five.

## Flight model

The solver rates each tested engine at sea level and in vacuum. Test altitude changes the bench readings only.
The initial climb uses sea-level thrust, throttle, pitch, vehicle mass and Earth gravity without drag.
Frame, payload and hardware affect mass and steering through a simplified center-of-mass model.
Vacuum performance, pump power and cooling influence cruise speed, fuel consumption and heating.

The game compresses travel distances and time. It uses simplified resource budgets, maneuver diagrams and
landing physics for teaching. Pluto's final maneuver has its own upper-stage budget. The atlas uses schematic orbits.
Replays show sampled telemetry from ascent and cruise, with up to 78 seconds of data per flight.

The original **Full simulator** provides the complete thermodynamics tools documented below.
Use **Play Orbital Frontier** in the lab sidebar to return to the game.

Further reading includes NASA’s [Saturn facts](https://science.nasa.gov/saturn/facts/),
[orbits and Kepler’s laws](https://science.nasa.gov/solar-system/orbits-and-keplers-laws/) and
[rocket thrust equation](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/rocket-thrust-equation/).

The game needs a WebGL-capable browser. Three.js and the Barlow and Russo One fonts are bundled with their
licenses in `viz/orbital/vendor/`. No JavaScript build or external asset server is needed.
To run the optional game rules tests with Node.js 22.12 or later, use `node --test tests/orbital.test.mjs`.

## Rocket Engine Virtual Thermodynamics Lab (AME 310)

The lab is an interactive Streamlit simulator of a liquid rocket engine with a 3-D animated view.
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

The supported Streamlit range is 1.41 through 1.50 (`>=1.41,<1.51` in `requirements.txt`). Local and deployed
installs use that range. GitHub Actions runs the tests on Python 3.9 and 3.12 for pushes to `main` and for pull
requests. A separate Python 3.9 job tests the minimum supported Streamlit version.

## Using the lab
* **Navigation:** a left rail with line icons (Home · Mission Mode · Investigations · Achievements · Full Engine
  Lab · Basic Lab · Engine Explorer · Sweep · Compare runs · Validation · Assumptions). A bar at the top of every
  page shows the latest run's thrust, Isp and chamber pressure, plus four panels: **Saved** runs (remove them or
  jump to Comparison), **Missions** (status of every chapter by tier), **Quiz** (score per investigation) and
  **Badges** (latest achievements).
* **Engine Explorer:** one part of the engine at a time (tanks, pumps, valves & injector, cooling jacket, chamber,
  nozzle, turbopump, exhaust & atmosphere): what it does, whether it is a transient control volume or a steady-flow
  device, its governing equations, its assumptions, where to change it, and live values plus a chart from your
  latest run (or the default engine). The flow diagram highlights the selected part.
* **Engine Explorer · Assembly workbench:** a parts tray (nozzles, cooling jackets, turbopumps, valves & injectors),
  an engine canvas with four labelled slots and an inspector. Drag a part onto a slot (mouse or touch), or click a
  part and then a slot, or use Tab and Enter; the compatible slot lights up and a wrong drop says why it was
  rejected. Replace, remove, undo and reset as you like. Each part sets a few Full Engine Lab controls (shown in the
  inspector, "lab now → this part") through the same limits as the sliders. **Apply to Full Engine Lab** updates
  only those controls; the lab keeps showing your previous run (marked *Previous run*) until you press Ignite.
  The same workbench is the only control in Mission Mode's *Chapter 9 · Spare Parts*.
* **Assumptions & equations:** one card per component with its equations shown large.
* **Controls live on the page.** Each lab has a tabbed control panel (propellant & pumps, valves, chamber & nozzle,
  cooling, turbopump, flight & timing, advanced). A **live preview** under it shows where the engine will settle
  (thrust, Isp, chamber pressure, wall and fuel temperatures against their limits) as you move any slider; the big
  button then runs the full start-up → burn → shutdown simulation. The sidebar is only for navigation and progress.
* **Results come in tabs:** 3-D view · launch replay · over time (one chart per quantity, each with a *what to look
  for* line) · inspect an instant · energy & power · steady vs transient · mixture map · data & checks.
* **3-D view with telemetry:** drag to rotate, scroll to zoom. Beside the model, one card per measured output
  (thrust, chamber pressure, Isp, hottest wall, fuel into the injector, propellant left) shows a large value, its
  unit, a one-line explanation and a text status coloured against a real limit or a mission target ("Above wall
  limit", "Below mission target", "Unavailable" when the model has no such value). Play, Pause, Restart, step frame
  by frame, or jump to Ignition, a Throttle change or Shutdown: the model, the clock and every card follow the same
  frame. Click a card for its history. Under the controls, **Inputs you can edit** (expansion ratio, valve openings)
  change the lab's controls for the next run; click the nozzle or a valve in the model to open them. Mission locks
  are respected. Playback runs in the browser and never reruns the app.
* **Launch replay:** the run as a vehicle on a timeline, with the altitude profile, readouts and events on one
  clock. A climb plays as a *Prescribed ascent* (the altitude you chose, which sets the outside pressure; it is not a
  trajectory computed from thrust); a run without a flight profile fires on a test stand. Mission attempts end on
  their status and final event, failed ones included.
* **Flight Missions (optional track in Mission Mode):** *Reach Low Earth Orbit*, *Reach Geostationary Orbit* and
  *Deliver a Payload* fly a whole launcher with a small educational flight model (`core/flight.py`): a planar
  point-mass ascent with drag and scripted guidance, Kepler coasts and impulsive orbit burns (see that module's
  ASSUMPTIONS and the in-app *Educational approximations*). The objectives read the computed orbit: perigee and
  apogee for LEO; eccentricity, a period within 0.5% of one sidereal day and inclination for GEO; the orbit at the
  release event for the payload. The payload checklist identifies a launch that fell back before reaching orbit.
  Every objective shows the target, the result, and why it passed or failed. *One choice, two results* re-flies
  the plan with one choice changed. Progress is kept apart from the campaign.
* **Mission Mode: a story campaign.** You join a (fictional) NASA engine program as a junior propulsion engineer and
  work through ten chapters, from the first test-stand firing to the flight engine, in five difficulty tiers:
  **Easy → Hard → Extreme → Expert → Impossible**. Each chapter opens with a briefing from a character, lists its
  objectives up front, and unlocks the next chapter when cleared (scores are engineering-based: efficiency vs the
  best achievable, margins, pump power). Expert and Impossible chapters need several coordinated changes; the tests
  prove each one fails with any single fix and passes with a known solution. *Instructor mode* unlocks every
  chapter for demos and grading. The sidebar tracks your rank and total score. *Chapter 9 · Spare Parts* (Expert)
  has no sliders: you build the engine on the assembly workbench, one shelf part per slot, for a 0 → 20 km climb on
  a turbine-driven pump set. The tests check that each wrong part fails its own objective (a sea-level nozzle the
  Isp, an altitude nozzle separation, a bare wall the wall limit, no turbine the power balance).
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
  flight.py             educational launcher flight model: ascent, Kepler coasts, impulsive orbit burns
  transient.py          basic lab: chamber + gas tank ODEs
  engine.py             full engine: feed network + chamber ODEs + steady operating point
  numerics.py           robust stiff-ODE integration (BDF / Radau / LSODA ladder)
  validation.py         mass/energy balances, analytical comparisons, reference benchmarks, solver-tolerance studies
  performance.py        run-level metrics for Comparison Mode: jet kinetic energy, conversion efficiency, pump work
  sweep.py              one-parameter sweeps of the steady operating point (optionally with transients)
  investigations.py     the five report investigations (shared by the app, the tool and the tests)
  export.py             run histories / summaries as tables and CSV
game/
  missions.py           ten missions: objective checklist (required vs achieved), engineering-based score, tips,
                        and a known solution per mission that the tests replay
  campaign.py           the Mission Mode storyline: tiers, chapters, characters, unlock order
  quiz.py               Investigations Lab quizzes, generated from each investigation's data
  achievements.py       badges checked on every run (Free Play or missions) and on campaign/quiz progress
  assembly.py           Engine Explorer workbench: parts, slots, placement rules, the shared control limits, and
                        how a build becomes mission settings (Spare Parts chapter)
  flight_missions.py    the optional Flight Missions (LEO, GEO, payload delivery) on core/flight.py
viz/
  scene3d.py            3-D animated cutaway engine (Mach, wall temperature, coolant temperature, plume, tank levels)
  plots.py              time histories, wall/jacket profiles, O/F map, energy bars, comparisons, climb, power, sweeps
  diagram.py            block schematic (transient CVs dashed, SSSF devices solid)
  explorer.py           selectable engine cutaway and annotated sketches for each component
  workbench.py          the Assembly workbench page (drag and drop, click and keyboard placement)
  replay.py             Launch Replay (prescribed ascent, test stand, or a flight-model mission)
  bridge/index.html     a tiny two-way Streamlit component that hosts these pages and returns explicit actions
  hostjs.py             the page side of that bridge, plus the shared light/dark colour tokens
app.py                THE LAB: menu, Basic Lab, Full Engine Lab, Missions, Sweeps, Investigations, Comparison,
                      Validation & Benchmarks, Assumptions
tools/                combustion-table generator (needs `pip install cantera`) and report-data script
                      (`python tools/run_investigations.py results.json`); neither is needed to run the app
tests/                pytest checks against textbook tables, CEA reference points and conservation laws,
                      plus Streamlit UI smoke tests
docs/                 simulator guide, interactive projects, and screenshots in images/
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
* Full Engine chamber first law over the whole run. The validation check for
  $\Delta U = \sum H_{\mathrm{in}} - \sum H_{\mathrm{out}}$ passes at a relative error below $10^{-4}$.
* Mid-burn throttle: the chamber settles to the algebraic steady point at the new valve opening
* Full Engine solver sensitivity checks total impulse, steady $p_c$, and propellant used at
  $\mathrm{rtol} = 10^{-5}$ and $10^{-9}$. Each check passes at a relative difference below $0.1\%$.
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
