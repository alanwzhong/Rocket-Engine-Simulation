import {clamp} from "./program.js";

export function newFlight(stats,destination,contract=-1,sandbox=false) {
  return {stats,destination,contract,sandbox,fuel:stats.fuel,heat:18,peak:18,charge:100,throttle:100,
    pitch:0,alt:0,vertical:0,offset:0,stage:false,separation:0,manual:false,cockpit:false,
    elapsed:0,damage:false,samples:[],message:"Control • Ignition sequence",fault:null};
}

export function updateShip(f,dt,burn,boost,launch,coast) {
  const s=f.stats;
  f.elapsed+=dt;
  if(f.stage) f.separation+=dt;
  if(!f.manual && launch && f.elapsed>3) f.pitch=Math.min(12,(f.elapsed-3)*5);
  if(!f.manual && f.elapsed>=4.6) f.stage=true;
  if(f.elapsed>=5 && !f.stage && f.manual) f.message="Control • Drop the spent stage";
  if(f.charge<=8) f.recharging=true;
  if(f.charge>=35) f.recharging=false;
  const factor=(boost && !f.recharging && burn && f.throttle>0 && !launch)?1:0;
  f.boost=!!factor;
  f.charge=clamp(f.charge+dt*(factor?-12:coast?12:4),0,100);
  const throttle=burn ? f.throttle/100 : 0;
  f.power=throttle*(factor?1.7:1);
  if(!f.sandbox) f.fuel=Math.max(0,f.fuel-dt*f.power*s.consumption*(f.stage?1.65:2.35));
  f.heat=clamp(f.heat+dt*(f.power*9*s.thermal-(2.6+f.heat*.064)*s.cooling),15,125);
  f.peak=Math.max(f.peak,f.heat);
  if(f.heat>=98) f.damage=true;
  if(f.heat>87) f.message="Heat warning • Throttle back or coast";
  else if(f.damage) f.message="Pump damaged • Coast below 60% heat to repair";
  else if(f.recharging) f.message="Recharging • Boost resumes at 35%";
  else if(f.elapsed>5 && f.stage) f.message=f.fuel<25?"Low fuel • Coast between burns":"Control • Trajectory stable";
  else if(f.elapsed>2 && f.elapsed<4.6) f.message="Control • Positive climb";
  if(f.damage && coast && f.heat<60) {
    f.damage=false;
    f.message="Control • Pump back online";
  }
  if(!f.sandbox) {
    if(f.heat>=117) f.fault="Thermal shutdown. Reduce throttle or select a cooler lab design.";
    if(!f.fuel) f.fault="Fuel exhausted. Try a lighter frame, an efficient engine or the reserve tanks.";
  }
  if(launch && f.elapsed>2) {
    const a=s.thrust*throttle/s.mass;
    f.acceleration=a*Math.cos(f.pitch*Math.PI/180)-9.80665;
    f.vertical+=f.acceleration*dt;
    f.alt=Math.max(0,f.alt+f.vertical*dt);
    if(!f.alt) f.vertical=0;
    f.offset+=Math.sin(f.pitch*Math.PI/180)*dt*a*.4;
  }
  if(f.elapsed>=5 && !f.alt && !f.sandbox) f.fault="No liftoff. Increase throttle or improve thrust-to-weight.";
}

export function instrumentPanel(f) {
  return `<aside id="systems">
    <div class="meters">${["Fuel","Heat","Power"].map((label,i)=>`<label>${label}<b id="instrument${i}"></b>
      <progress max="100" id="bar${i}"></progress></label>`).join("")}</div>
    <div class="lever"><label>Throttle <output id="setting">100%</output></label>
    <input type="range" id="throttle" aria-label="Throttle" min="0" max="100" value="100"></div>
    <div class="lever" id="ascent"><label>Pitch <output id="pitchAngle">0°</output></label>
    <input type="range" id="pitch" aria-label="Launch pitch" min="-35" max="35" value="0"></div>
    <div class="switches"><button id="cameraMode">Cockpit</button>
    <button id="separate">Stage</button></div>
    <span id="radio" role="status"></span></aside>
    <div id="canopy" hidden><i></i><b>＋</b></div>`;
}

export function attachInstruments(f) {
  const el=id=>document.getElementById(id);
  el("throttle").oninput=e=>{f.throttle=+e.target.value;el("setting").textContent=f.throttle+"%";};
  el("pitch").oninput=e=>{f.pitch=+e.target.value;f.manual=true;};
  el("cameraMode").onclick=e=>{
    f.cockpit=!f.cockpit;
    e.currentTarget.textContent=f.cockpit?"Chase":"Cockpit";
    el("canopy").hidden=!f.cockpit;
  };
  el("separate").onclick=()=>{if(f.elapsed>3) f.stage=true;};
  f.render=()=>{
    const set=(id,value)=>{if(el(id).textContent!==value) el(id).textContent=value;};
    [f.fuel/f.stats.fuel*100,f.heat,f.charge].forEach((v,i)=>{
      const percent=Math.round(v);
      if(el("bar"+i).value!==percent) el("bar"+i).value=percent;
      set("instrument"+i,!i && f.sandbox?"∞":percent+"%");
    });
    el("ascent").hidden=f.elapsed>=5;
    el("separate").disabled=f.stage || f.elapsed<=3;
    set("separate",f.stage?"Staged":"Stage");
    set("radio",f.message);
    set("pitchAngle",Math.round(f.pitch)+"°");
    if(!f.manual) el("pitch").value=f.pitch;
  };
}

// A filtered noise loop and a low oscillator share one throttle envelope.
export function engineSound(audio) {
  const gain=audio.createGain(),filter=audio.createBiquadFilter(),osc=audio.createOscillator();
  gain.gain.value=0;
  gain.connect(audio.destination);
  const source=audio.createBufferSource();
  source.buffer=audio.createBuffer(1,audio.sampleRate*2,audio.sampleRate);
  const samples=source.buffer.getChannelData(0);
  for(let i=0;i<samples.length;i++) samples[i]=Math.random()*2-1;
  source.loop=true;
  filter.type="lowpass";
  source.connect(filter).connect(gain);
  osc.type="triangle";
  osc.connect(gain);
  source.start();osc.start();
  return level=>{
    gain.gain.setTargetAtTime(level*.066,audio.currentTime,.08);
    filter.frequency.setTargetAtTime(180+level*1220,audio.currentTime,.1);
    osc.frequency.setTargetAtTime(39+level*34,audio.currentTime,.08);
  };
}
