import {clamp} from "./program.js";

export const activities={
  moon:["Tranquility landing","Steer over the glowing pad. Hold Burn to brake. Touch down within 2 m of center, below 2.5 m/s vertical and 1.5 m/s sideways."],
  mars:["Rover traverse","Deploy your rover, drive to the three glowing outcrops and stop to drill a sample at each one."],
  europa:["Ice survey","Drive to the three marked fractures and sample the ice. Watch for the rising heat signature from tidal flexing."],
  titan:["Haze explorer","Fly the drone to each glowing zone. Adjust lift to match the target height, then scan."],
  dock:["Station approach","Match the station’s horizontal position and close at 0.8 m/s or less. Hold Brake to slow down."],
  rescue:["Orbital rescue","Spacewalk from the airlock. Use the jets to reach the drifting pilot and brake below 0.8 m/s."],
  entry:["Atmospheric return","Keep the capsule inside the safe heating band. A steeper descent sheds speed sooner but heats the shield faster."],
  venus:["Pressure probe","Release the probe. Deploy the parachute when pressure loading drops below 12 kPa, then land below 8 m/s."],
  power:["Night-side power","Allocate 100 W between heat, communications and science. Keep the cabin warm and upload 100 units of data."],
  thermal:["Solar exposure","Balance cooling and engine output for 15 seconds. Keep heat under 100% and produce 800 thrust units."],
  flyby:["Gravity assist","Drag the approach vector to bend your path through the target. Commit the flyby when the outgoing velocity aligns."],
  plane:["Plane change","Rotate the velocity vector into the target plane. Burn near the slow end of the orbit to keep the cost under 4 km/s."],
  insert:["Satellite insertion","Set the tangential speed to make a circular orbit, then ignite inside the green release window."],
  reserve:["Last burn","Choose a propellant allocation that supplies 2.2 km/s of Δv and leaves at least 12% of the starting mass in reserve."],
};
export const itinerary=["moon","mars","flyby",null,"power","entry","thermal","venus","plane","reserve",null,"europa","titan"];
export const assignments=["insert","rescue","dock","europa","titan","moon"];
export const orbital=["flyby","plane","insert","reserve"];
export const systems=["power","thermal","entry","venus"];
export const surface=["moon","mars","europa","titan","dock","rescue"];
const sites=[-2,4,-5];
const heights=[2,6,3];

export function activity(kind,flight,assist=false) {
  const a={kind,assist,t:0,x:-4,y:kind==="moon"?26:kind==="titan"?1:12,vx:0,vy:kind==="moon"?-2:-2.1,
    tx:0,ty:0,score:0,count:0,heat:kind==="entry"?28:60,load:40,throttle:75,cool:30,
    fuel:100,shield:false,angle:20,speed:7.1,percent:30,feedback:"",pressed:new Set(),precise:!assist,
    phase:0,done:false,failed:"",burn:0,flight};
  if(kind==="mars" || kind==="europa") a.y=0;
  if(kind==="power") {a.throttle=45;a.cool=35;}
  if(kind==="entry") a.angle=38;
  if(kind==="venus") {a.y=1080;a.vy=-80;}
  if(kind==="reserve") a.percent=42;
  return a;
}

export function orbitData(a) {
  const {kind,t,angle,speed,percent}=a;
  const phase=t*1.05;
  if(kind==="flyby") {
    const bend=2*Math.atan(1/Math.max(.01,angle/35))*180/Math.PI;
    return {phase,ok:Math.abs(bend-62)<4,amount:bend,goal:62,
      text:`Bend ${bend.toFixed(1)}° · target 62° · closer passes turn more`};
  }
  if(kind==="plane") {
    const v=5+2.4*Math.cos(phase),cost=2*v*Math.sin(angle*Math.PI/360);
    return {phase,amount:angle,goal:60,ok:Math.abs(angle-60)<=3 && cost<=4,
      text:`${angle}° / 60° · speed ${v.toFixed(1)} km/s · Δv ${cost.toFixed(1)} / 4 km/s`};
  }
  if(kind==="insert") {
    const e=Math.abs((speed/7.6)**2-1);
    return {phase,amount:speed,goal:7.6,ok:e<.025 && Math.abs(Math.cos(phase))>.86,
      text:`${speed.toFixed(2)} km/s · eccentricity ${e.toFixed(3)} · aim below 0.025`};
  }
  const exhaust=a.flight.stats.vacIsp*.00980665;
  const dv=exhaust*Math.log(1/(1-percent/100));
  const target=Math.min(2.2,exhaust*Math.log(1/.42));
  return {phase,amount:percent,goal:100*(1-Math.exp(-target/exhaust)),ok:dv>=target&&percent<=60,
    text:`Δv ${dv.toFixed(2)} / ${target.toFixed(2)} km/s · reserve ${72-percent}% / 12%`};
}

export function interact(a) {
  if(a.failed||a.done||a.burn) return;
  if(orbital.includes(a.kind)) {
    const data=orbitData(a);
    if(data.ok) {
      a.burn=1;
      a.feedback="Trajectory locked";
      // Pluto uses a separate upper stage with its own propellant budget.
      if(a.kind!=="reserve") a.flight.fuel*=.96;
    }
    else {a.precise=false;a.feedback={plane:"Set 60° and wait for lower speed.",flyby:"Try a pass near 58 units.",
      reserve:"Use the smallest allocation that reaches the target.",insert:"Try 7.60 km/s while the marker is green."}[a.kind];}
  } else if(a.kind==="venus") {
    if(a.load>12) a.failed="The parachute tore above its load limit. Wait for 12 kPa or less.";
    else a.shield=true;
  } else if(a.kind==="thermal") a.shield=!a.shield;
  else if(["mars","europa","titan"].includes(a.kind)) {
    if(Math.abs(a.x-a.tx)<1 && Math.abs(a.y-a.ty)<1 && Math.abs(a.vx)<1.5) {
      a.count++;
      a.tx=sites[a.count]??a.tx;
      if(a.kind==="titan") a.ty=heights[a.count]??a.ty;
      a.feedback=a.kind==="europa"?`Fracture ${a.count} · thermal anomaly +${a.count*2} K`:`Sample ${a.count} secured`;
      if(a.count===3) a.done=true;
    } else a.feedback="Move closer and release the drive controls before sampling.";
  }
}

export function updateActivity(a,dt) {
  if(a.done||a.failed) return;
  if(!a.burn) a.t+=dt;
  const {kind,t,assist,pressed}=a;
  const limit=clamp;
  let dir=Number(pressed.has("right"))-Number(pressed.has("left"));
  let up=pressed.has("up");
  if(orbital.includes(kind)) {
    if(a.burn) {a.burn+=dt;if(a.burn>2.45)a.done=true;return;}
    if(assist && t>1) {
      a.angle=kind==="flyby"?58:60;a.speed=7.6;
      a.percent=Math.ceil(orbitData(a).goal);
      if(orbitData(a).ok) interact(a);
    }
    return;
  }
  if(["mars","europa","titan"].includes(kind)) {
    a.tx=sites[a.count];a.ty=kind==="titan"?heights[a.count]:0;
    if(assist) dir=limit((a.tx-a.x)*1.3,-1,1);
    a.vx+=(dir*3.6-a.vx)*Math.min(1,dt*6);
    a.x=limit(a.x+dt*a.vx,-7,7);
    if(kind==="titan") {
      const lift=assist?limit(a.ty-a.y,-1,1):up?1:pressed.has("down")?-1:0;
      a.vy+=(lift*3-a.vy)*Math.min(1,dt*5);
      a.y=limit(a.y+a.vy*dt,.4,7);
    }
    if(assist && Math.abs(a.x-a.tx)<.35 && Math.abs(a.y-a.ty)<.3 && Math.abs(a.vx)<1) interact(a);
    return;
  }
  if(kind==="moon"||kind==="rescue"||kind==="dock") {
    const lunar=kind==="moon";
    a.tx=kind==="rescue"?Math.sin(t*.55)*1.3:kind==="dock"?Math.sin(t*.35)*.65:0;
    if(assist) dir=limit((a.tx-a.x)*.75-a.vx*.53,-1,1);
    a.vx+=(dir*4-a.vx*1.4)*dt;
    a.x=limit(a.x+a.vx*dt,-7,7);
    if(assist) up=-a.vy>(lunar?Math.min(4,1.1+a.y*.5):Math.min(2,.45+a.y*.55));
    up=up&&a.fuel>0;
    a.firing=up;
    const gravity=lunar?1.62:.45;
    a.vy+=(up?(lunar?4.7:2.3)-gravity:-gravity)*dt;
    if(up) a.fuel=Math.max(0,a.fuel-dt*7);
    a.y+=a.vy*dt;
    if(a.y<=0) {
      const centered=Math.abs(a.x-a.tx)<(lunar?2:1.15);
      const soft=-a.vy<=(lunar?2.5:.8) && Math.abs(a.vx)<=(lunar?1.5:1);
      if(!centered || !soft) a.failed=`Miss by ${Math.abs(a.x-a.tx).toFixed(1)} m · contact speed ${Math.abs(a.vy).toFixed(1)} m/s. ${centered?"Brake earlier.":"Align with the glowing target."}`;
      else {a.done=true;a.precise&&=Math.abs(a.x-a.tx)<.85;}
    }
    return;
  }
  if(kind==="entry") {
    if(assist) a.angle=24;
    const rate=a.angle/30;
    a.heat+=dt*(rate*14-8.4);
    a.score+=dt*rate*10;
    if(a.heat>100) a.failed="The shield overheated. Try a shallower angle.";
    if(t>20 && a.score<100) a.failed="You skipped out of the atmosphere. Use a steeper path.";
    a.done=a.score>=100&&!a.failed;
    a.precise&&=a.heat<75;
  }
  if(kind==="venus") {
    a.load=32*(a.vy/80)**2;
    if(assist && a.load<11) a.shield=true;
    a.vy+=((a.shield?-5:-27)-a.vy)*dt*(a.shield?1.7:.34);
    a.y+=a.vy*dt*4;
    if(a.y<=0) {
      if(-a.vy>8) a.failed="Impact too fast. Deploy the chute earlier within the load limit.";
      else a.done=true;
    }
  }
  if(kind==="power") {
    if(assist) {a.throttle=36;a.cool=28;}
    const science=100-a.throttle-a.cool;
    a.heat+=dt*(a.throttle-35)*.24;
    a.score+=dt*Math.max(0,Math.min(science,a.cool*1.3))*.36;
    if(a.heat<30 || a.heat>85 || t>=18&&a.score<100) a.failed="Balance the heater near 35 W and split the rest between radio and science.";
    a.done=a.score>=100&&!a.failed;
  }
  if(kind==="thermal") {
    if(assist) {a.shield=true;a.cool=70;a.throttle=64;}
    a.heat+=dt*(a.throttle*.17-a.cool*.105-(a.shield?6:0));
    a.score+=dt*a.throttle*(a.shield?.95:1);
    if(a.heat>=100 || t>=15&&a.score<800) a.failed="Deploy the radiator and balance cooling with at least 57% throttle.";
    a.done=t>=15&&!a.failed;
  }
}
