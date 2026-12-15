// IDs 0–7 belong to the original campaign. Keep them stable for returning pilots.
export const parts = [
  ["Combustion chamber", "power", "Converts chemical energy to heat"],
  ["Cooling jacket", "ring", "Transfers wall heat to fuel"],
  ["Exhaust bell", "bell", "Expands gas to produce thrust"],
  ["Vector fins", "fins", "Turn 35% faster"],
  ["Twin boosters", "boost", "Cruise 25% faster"],
  ["Solar wings", "solar", "Stronger boost"],
  ["Signal beacon", "signal", "Marks nearby worlds"],
  ["Ion drive", "ion", "Blue plume · +30% speed"],
  ["Pump impeller", "orbit", "Raises supply pressures by 10%", "pump"],
  ["Film manifold", "ring", "Diverts 10% of fuel for cooling", "film"],
  ["Bell extension", "bell", "Doubles nozzle area ratio", "extension"],
  ["Pump bearings", "settings", "Pump efficiency rises to 80%", "bearings"],
  ["Injector insert", "target", "15% more effective flow area", "injector"],
  ["Feed pump", "orbit", "Pressurizes liquid propellants"],
  ["Injector plate", "target", "Sprays fuel and oxygen"],
  ["Metering valves", "settings", "Control the mixture ratio"],
];

export const required = [13,15,14,0,1,2];
export const hardware = [8,9,10,11,12];

const q = (question, answers, correct, hint, fact) => ({question, answers, correct, hint, fact});
export const missions = [
  {
    name:"Moon", title:"Vacuum ignition", color:"#afb9c9", reward:8, tier:"Cadet",
    questions:[
      q("Why can a liquid rocket fire above the Moon, where there is almost no air?",
        ["The nozzle stores air","The rocket carries oxidizer","Gravity ignites the fuel"], 1,
        "Think about what flows through the injector plate.", "The injector supplies both fuel and oxidizer. Combustion needs no outside air."),
      q("A 600 kg lander has 1,800 N of upward thrust. Lunar gravity is 1.6 m/s². What is its net upward acceleration?",
        ["1.4 m/s²","3.0 m/s²","4.6 m/s²"], 0,
        "Divide thrust by mass, then subtract gravity.", "Thrust gives 1,800 ÷ 600 = 3 m/s². Gravity subtracts 1.6 m/s², leaving 1.4 m/s²."),
    ],
  },
  {
    name:"Mars", title:"Thin air", color:"#dd754e", reward:3, tier:"Cadet",
    questions:[
      q("At fixed exhaust conditions, what happens to thrust as outside pressure falls?",
        ["It falls","It stays constant","It rises"], 2,
        "The pressure term is (exit pressure − outside pressure) × exit area.", "The atmosphere pushes back less. Test the same nozzle at sea level and at 30 km in the combustion lab."),
      q("The injector delivers 1.5 kg/s of fuel and 4.5 kg/s of oxygen. What is the oxidizer-to-fuel mass ratio?",
        ["0.33","3.0","6.0"], 1,
        "O/F is oxygen flow divided by fuel flow.", "4.5 ÷ 1.5 = 3. This ratio affects combustion temperature and exhaust composition."),
    ],
  },
  {
    name:"Jupiter", title:"Gravity well", color:"#e2b289", reward:9, tier:"Pilot", gates:[-1,0,1],
    field:"Debris crossing",
    questions:[
      q("At twice the distance from Jupiter’s center, how strong is its gravitational pull on the same craft?",
        ["One quarter","One half","Twice as strong"], 0,
        "Gravity varies as 1/r². Measure r from the center.", "Doubling r multiplies the denominator by four, so the gravitational pull drops to 25%."),
      q("A pump delivers 52 kW to a liquid at 65% efficiency. How much shaft power must it receive?",
        ["34 kW","67 kW","80 kW"], 2,
        "Efficiency = useful power ÷ input power.", "52 kW ÷ 0.65 = 80 kW. The remaining 28 kW is lost, largely as heat."),
    ],
  },
  {
    name:"Saturn", title:"Ring crossing", color:"#e6cc92", reward:4, tier:"Pilot", gates:[1,0,-1,1],
    field:"Ring ice",
    questions:[
      q("Two ice chunks orbit Saturn in circles. The outer one is four times as far from Saturn’s center. How fast does it move?",
        ["Four times as fast","Half as fast","One quarter as fast"], 1,
        "Circular orbital speed is √(GM/r).", "The speed ratio is √(1/4) = 1/2. Inner ring particles outrun outer particles."),
      q("A sideways thruster gives a 400 kg craft a 600 N push for 2 seconds. What lateral speed change does it produce?",
        ["3 m/s","1.5 m/s","6 m/s"], 0,
        "Impulse is force × duration. Divide by mass.", "The impulse is 1,200 N·s. Dividing by 400 kg gives 3 m/s. A second, opposite push cancels the drift."),
    ],
  },
  {
    name:"Neptune", title:"Distant sunlight", color:"#5278fa", reward:10, tier:"Specialist",
    questions:[
      q("At 30 times Earth’s distance from the Sun, what fraction of Earth’s solar flux reaches your panels?",
        ["1/30","1/60","1/900"], 2,
        "The light spreads over an area proportional to distance squared.", "At 30 times the distance, the same power spreads over 30² = 900 times the area."),
      q("A nozzle has a 0.020 m² exit. If exit pressure exceeds ambient by 25 kPa, what is the pressure contribution to thrust?",
        ["50 N","500 N","1,250 N"], 1,
        "Convert kPa to Pa before multiplying by area.", "25,000 Pa × 0.020 m² = 500 N. This adds to momentum thrust."),
    ],
  },
  {
    name:"Earth", title:"Orbital return", color:"#268ce2", reward:5, tier:"Specialist", gates:[-1,1,0,1,-1],
    field:"Orbital debris",
    questions:[
      q("A satellite moves to a circular orbit with four times the original radius. How does its orbital period change?",
        ["It becomes 8 times longer","It doubles","It becomes 16 times longer"], 0,
        "Kepler’s third law gives T² proportional to r³.", "The period ratio is √(4³) = 8. Larger orbits cover more distance at lower speed."),
      q("A steady burn produces 19.62 kN while consuming 8 kg/s. With standard gravity 9.81 m/s², what is specific impulse?",
        ["2,452 s","250 s","160 s"], 1,
        "Use Isp = thrust ÷ (mass flow × standard gravity).", "19,620 ÷ (8 × 9.81) = 250 s. Higher specific impulse means more impulse per unit of propellant."),
    ],
  },
  {
    name:"Mercury", title:"Thermal balance", color:"#b5a99f", reward:11, tier:"Engineer",
    questions:[
      q("At 0.4 AU, a panel intercepts 6.25 times the solar flux at Earth. What area gives the same power at unchanged efficiency?",
        ["40% of the original","625% of the original","16% of the original"], 2,
        "For constant power, panel area varies inversely with flux.", "1 ÷ 6.25 = 0.16. The panel can be smaller, but it still needs to handle the more intense sunlight."),
      q("Coolant flows at 2 kg/s with heat capacity 3.5 kJ/(kg·K). If it absorbs 1.4 MW, what is its temperature rise?",
        ["200 K","400 K","700 K"], 0,
        "Use heat rate = mass flow × heat capacity × temperature rise.", "1,400 kW ÷ (2 × 3.5) = 200 K. Regenerative cooling moves this heat from the wall into the fuel."),
    ],
  },
  {
    name:"Venus", title:"Pressure limits", color:"#ffb253", reward:6, tier:"Engineer",
    questions:[
      q("During descent, gas density triples and speed halves. What happens to dynamic pressure?",
        ["It increases by 50%","It falls by 25%","It falls by 50%"], 1,
        "Dynamic pressure is ½ρv². Scale each factor separately.", "The ratio is 3 × (1/2)² = 0.75. Speed has a quadratic effect on aerodynamic loading."),
      q("A test gives 15 kN of axial momentum thrust. Exit pressure is 40 kPa below ambient over 0.05 m². What is total thrust?",
        ["17 kN","15 kN","13 kN"], 2,
        "Pressure thrust is negative when ambient pressure exceeds exit pressure.", "The pressure term is −40,000 × 0.05 = −2,000 N. Adding that to 15 kN gives 13 kN."),
    ],
  },
  {
    name:"Uranus", title:"Inclined approach", color:"#65dbe9", reward:12, tier:"Expert", gates:[1,-1,0,-1,1,0],
    field:"Outer ring ice",
    questions:[
      q("An orbit change rotates a 6 km/s velocity vector by 60° without changing its magnitude. What Δv is needed?",
        ["6 km/s","3 km/s","12 km/s"], 0,
        "For a pure plane change, Δv = 2v sin(angle/2). Use sin 30° = 0.5.", "2 × 6 × 0.5 = 6 km/s. A plane change costs less where orbital speed is lower."),
      q("An engine needs 100 kW of hydraulic power. Pump efficiency rises from 65% to 80%. How much shaft power is saved?",
        ["15 kW","About 29 kW","About 54 kW"], 1,
        "Compute both input powers before subtracting.", "100/0.65 − 100/0.80 ≈ 28.85 kW. The pump bearings upgrade lets you compare these efficiencies in the lab."),
    ],
  },
  {
    name:"Pluto", title:"Reserve budget", color:"#c3a68e", reward:7, tier:"Expert", gates:[-1,1,-1,0,1,-1,1],
    field:"Kuiper belt fragments",
    questions:[
      q("A stage starts at 8 tonnes and finishes at 2 tonnes. Effective exhaust speed is 3 km/s. Using ln 4 ≈ 1.386, what is its ideal Δv?",
        ["1.39 km/s","12 km/s","4.16 km/s"], 2,
        "Apply the rocket equation Δv = exhaust speed × ln(initial mass / final mass).", "3 × ln(8/2) ≈ 4.16 km/s. Doubling the mass ratio adds a fixed Δv instead of doubling it."),
      q("A burn needs 3.0 km/s plus a 10% Δv reserve. At 3.0 km/s effective exhaust speed, what initial-to-final mass ratio is required?",
        ["About 3.0","About 2.1","About 1.1"], 0,
        "Invert the rocket equation with 3.3 km/s. Use e¹·¹ ≈ 3.00.", "Required ratio = exp(3.3/3.0) ≈ 3.0. About two thirds of the initial mass must be expendable propellant in this ideal model."),
    ],
  },
];

export const worlds = [...missions, {name:"Sun", color:"#ffad32"},
  {name:"Europa",color:"#d3dce2"},{name:"Titan",color:"#dca040"}];
export const earth = 5;
export const ready = save => required.every(i => save.fitted[i]);
export const unlocked = save => save.completed === missions.length || save.legacy === 5;
export const available = (save,i) => required.includes(i) || (i>=3 && i<3+save.legacy) ||
  missions.slice(0,save.completed).some(m => m.reward===i);

export function loadProgress(data = {}) {
  const completed = Number.isInteger(data?.completed) ? Math.max(0,Math.min(missions.length,data.completed)) : 0;
  // A pilot who already completed the five-stop campaign keeps free flight and old hardware.
  const legacy = data?.version === 2 ? (Number.isInteger(data.legacy) ? Math.max(0,Math.min(5,data.legacy)) : 0)
    : Math.min(5,completed);
  const save = {version:2, completed, legacy, sound:data?.sound!==false, motion:data?.motion!==false};
  save.fitted = parts.map((_,i)=>available(save,i) && (data?.fitted?.[i]===true ||
    (data?.version!==2 && data?.mounted===true && i>=13)));
  save.mounted = ready(save) && data?.mounted===true;
  return save;
}

export function fit(save, part, value=true) {
  if(!Number.isInteger(part) || !available(save,part)) return false;
  save.fitted[part]=value;
  if(required.includes(part) && !value) save.mounted=false;
  return true;
}

export function mount(save) {
  save.mounted=ready(save);
  return save.mounted;
}

export function canFly(save, index, sandbox) {
  if (!save.mounted || !Number.isInteger(index) || !worlds[index]) return false;
  return sandbox ? unlocked(save) : index<missions.length && index<=save.completed;
}

export function attempt(save,index) {
  let step=0;
  return {
    get step() {return step;},
    get question() {return missions[index]?.questions[step];},
    answer(choice) {
      if(!canFly(save,index,false) || !this.question || choice!==this.question.correct) return false;
      step++;
      if(!this.question && save.completed===index) save.completed++;
      return true;
    },
  };
}
