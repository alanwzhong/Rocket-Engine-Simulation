import {available,hardware,parts,worlds} from "./expedition.js";

export const clamp=(x,a,b)=>Math.max(a,Math.min(x,b));
export const paints=["#ff5414","#1bc9eb","#8d69fa","#62d171","#ffba31","#ef4365"];
export const frames=["Scout","Freighter","Interceptor"];
export const insignia=["Stripes","Stars","Orbit"];
export const tech=[
  ["Avionics",1,0,-1,"15% faster steering"],
  ["Heat exchanger",2,100,0,"20% faster cooling"],
  ["Reserve tanks",2,180,0,"25% more fuel"],
  ["Composite hull",3,280,1,"Reduce dry mass by 95 kg"],
  ["Flight computer",3,300,2,"Lower cruise fuel use by 15%"],
];
export const contracts=[
  ["Satellite delivery",5,"Insert a communications satellite into Earth orbit.",180,45],
  ["Crew rescue",0,"Leave the airlock and recover a stranded pilot.",240,25],
  ["Cargo rendezvous",5,"Dock with the orbital station carrying supplies.",300,130],
  ["Europa survey",11,"Sample three fractures in the ice.",340,50],
  ["Titan scout",12,"Fly a research drone through three sample zones.",360,55],
  ["Lean launch",0,"Fly a design under 1,050 kg with at least 275 s sea-level Isp.",230,0],
];
export const facts=[
  "The Moon has no appreciable atmosphere. Landing requires powered braking.",
  "Mars has a thin atmosphere. A parachute alone cannot gently land a heavy rover.",
  "A flyby changes your velocity relative to the Sun by exchanging momentum with Jupiter.",
  "The bright rings are made mostly of water ice. Inner fragments orbit faster than outer ones.",
  "Sunlight weakens with the square of distance. Neptune receives roughly 1/900 of Earth’s sunlight.",
  "A return capsule sheds orbital energy through interactions with the atmosphere.",
  "Mercury’s sunlit surface receives intense radiation, making heat rejection critical.",
  "Venus has a dense carbon dioxide atmosphere. A large parachute can slow a probe dramatically.",
  "Uranus rotates almost on its side. Changing orbital planes costs less at lower orbital speed.",
  "Pluto takes about 248 Earth years to complete an orbit around the Sun.",
  "The Sun contains most of the mass of the solar system.",
  "Jupiter’s tides flex Europa. This heating helps sustain an ocean beneath the ice.",
  "Titan’s thick atmosphere and weak gravity make powered flight easier for a rotorcraft.",
];
export const rank=save=>["Cadet","Pilot","Specialist","Engineer","Commander","Flight director"][Math.floor(save.completed/2)];
export function newProgram(data,completed=0) {
  const base={name:"Pioneer",paint:0,frame:0,flag:0,engine:null,credits:300+completed*120,
    science:completed*2,tech:[],owned:[0],designs:[],log:[],stars:{},contracts:[],discoveries:[],diagnosed:[],predictions:0};
  if(!data || typeof data!=="object") return base;
  const p={...base,...data};
  for(const k of ["tech","owned","designs","log","contracts","discoveries","diagnosed"]) if(!Array.isArray(p[k])) p[k]=base[k];
  for(const k of ["frame","flag","paint"]) if(!Number.isInteger(p[k]) || p[k]<0 ||
    p[k]>=[frames.length,insignia.length,paints.length][["frame","flag","paint"].indexOf(k)]) p[k]=0;
  p.name=String(p.name).slice(0,24);
  return p;
}

export function vehicleStats(save,base,contract=-1) {
  const p=save.program,has=id=>p.tech.includes(id);
  const engine=p.engine?.flight||base;
  const payload=contracts[contract]?.[4]||0;
  // Game masses in kg and longitudinal offsets in m from the frame center.
  const engineParts=p.engine?.settings.upgrades.length??hardware.filter(i=>save.fitted[i]).length;
  const loads=[[payload,1.8],[5*engineParts,-2.4]];
  [[16,-1.4],[86,-.7],[29,.4],[7,2.1],[34,-2]].forEach((load,i)=>{
    if(save.fitted[i+3]) loads.push(load);
  });
  const mass=[1000,1110,930][p.frame]+loads.reduce((sum,[kg])=>sum+kg,0)-(has(3)?95:0);
  const balance=loads.reduce((sum,[kg,offset])=>sum+kg*offset,0)/mass;
  const fuel=[100,135,84][p.frame]*(has(2)?1.25:1);
  const agility=(has(0)?1.15:1)*[1,.9,1.17][p.frame]*1000/mass/(1+Math.abs(balance));
  const twr=engine.thrust/(mass*9.80665);
  const thermal=engine.wall/engine.limit;
  const consumption=(engine.vacuum/engine.vacIsp)/(19838/314)*(1+(engine.pump-80)*.001)*(has(4)?.85:1);
  const cooling=(has(1)?1.2:1)*clamp(1+(4.77-engine.drop)*.022,.55,1.3);
  return {...engine,mass,balance,twr,thermal,agility,fuel,consumption,cooling,payload};
}

export function fitTest(save,test) {
  save.program.engine={flight:{...test.flight},settings:structuredClone(test.settings)};
  for(const i of hardware) save.fitted[i]=available(save,i)&&test.settings.upgrades.includes(parts[i][3]);
}
export function blueprint(save) {
  const {name,paint,frame,flag,engine}=save.program;
  return structuredClone({name,paint,frame,flag,engine,fitted:save.fitted,mounted:save.mounted});
}
export function loadDesign(save,design) {
  const {fitted,mounted,name,frame,paint,flag,engine}=structuredClone(design);
  Object.assign(save.program,{name,frame,paint,flag,engine});
  save.fitted=parts.map((_,i)=>!!fitted[i]&&available(save,i));
  save.mounted=!!mounted && [0,1,2,13,14,15].every(i=>save.fitted[i]);
}
export function research(p,i) {
  const node=tech[i];
  if(!node || p.tech.includes(i)) return false;
  const [,rp,cost,parent]=node;
  if((parent>=0&&!p.tech.includes(parent))||p.science<rp||p.credits<cost) return false;
  p.science-=rp;p.credits-=cost;p.tech.push(i);
  return true;
}

export function debrief(save,flight,precision,wrong=0) {
  const p=save.program, {destination,contract}=flight;
  const reserve=flight.fuel/flight.stats.fuel;
  const stars=1+Number(reserve>=.4)+Number(precision && !wrong && flight.peak<98);
  const key=contract>=0?"c"+contract:destination;
  const first=!p.stars[key];
  const credits=first?(contracts[contract]?.[3]??120)+stars*20:stars*15;
  const science=first?2:Number(stars>p.stars[key]);
  p.stars[key]=Math.max(p.stars[key]||0,stars);
  p.credits+=credits;p.science+=science;
  if(!p.discoveries.includes(destination)) p.discoveries.push(destination);
  if(contract>=0 && !p.contracts.includes(contract)) p.contracts.push(contract);
  const entry={name:p.name,world:worlds[destination].name,stars,credits,science,reserve,
    mass:flight.stats.mass,isp:flight.stats.isp,peak:flight.peak,samples:flight.samples,paint:p.paint,
    task:contracts[contract]?.[0]||"Campaign"};
  p.log.unshift(entry);
  p.log.length=Math.min(20,p.log.length);
  return entry;
}

export const faults=[
  {name:"Hot wall", preset:{cooling:false}, goal:"Keep the wall below its limit while producing at least 17 kN.",
    check:v=>v.wall<v.wallLimit && v.thrust>=17},
  {name:"Expansion loss", preset:{ratio:12}, goal:"Bring exit pressure within 15% of ambient pressure.",
    check:v=>Math.abs(v.exit-v.ambient)<=v.ambient*.15},
  {name:"Low output", preset:{fuelValve:55,oxygenValve:55},
    goal:"Reach 18 kN while keeping pump power under 95 kW. Look for an impeller in the parts tray.",
    check:v=>v.thrust>=18 && v.pump<95},
];

export function diagnose(p,id,run) {
  const fault=faults[id];
  if(!fault) return "";
  if(run.settings.altitude!==0 || run.settings.fuel!=="methane") return "Use methane at sea level for this challenge.";
  if(!fault.check(run.values)) return fault.name+" · "+fault.goal;
  if(p.diagnosed.includes(id)) return fault.name+" solved again.";
  p.diagnosed.push(id);
  p.science++;
  return fault.name+" solved · +1 RP";
}
