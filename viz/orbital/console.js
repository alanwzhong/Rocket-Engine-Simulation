import {activities,interact,orbital,orbitData,surface,updateActivity} from "./activities.js";
import {preview,tunePower} from "./briefings.js";
import {clamp} from "./program.js";
const $=id=>document.getElementById(id);
const control=(key,text)=>`<button data-hold="${key}">${text}</button>`;
const range=(a,key,title,min,max,step=1)=>`<label>${title} <output id="read-${key}">${a[key]}</output>
<input aria-label="${title}" data-tune="${key}" type="range" min="${min}" max="${max}" step="${step}" value="${a[key]}"></label>`;
export function controls(a) {
  const k=a.kind;
  if(surface.includes(k)) return control("left","◀ Left")+control("right","Right ▶")+
    (k==="titan"?control("up","Lift")+control("down","Lower"):"")+
    (["mars","europa","titan"].includes(k)?control("action","Sample"):control("up",k==="moon"?"Burn":"Brake"));
  if(orbital.includes(k)) return (k==="insert"?range(a,"speed","Speed · km/s",6.6,8.6,.05):
    k==="reserve"?range(a,"percent","Allocate · %",20,70):range(a,"angle",k==="plane"?"Angle · °":"Pass distance",10,95))+
    control("action",k==="insert"?"Ignite":k==="flyby"?"Fly by":"Burn");
  if(k==="venus") return control("action","Open chute");
  if(k==="entry") return range(a,"angle","Entry angle · °",8,55);
  return range(a,"throttle",k==="power"?"Heater · W":"Throttle · %",0,100)+
    range(a,"cool",k==="power"?"Radio · W":"Coolant · %",0,100)+(k==="thermal"?control("action","Radiator"):"");
}

function trajectory(a) {
  const data=orbitData(a),{phase,ok,amount,goal}=data;
  const k=a.kind;
  const project=v=>(k==="insert"?(v-6.6)*65:k==="reserve"?v*2:v)*Math.PI/180;
  const color=ok?"#62f7d0":"#ffad58";
  const flyby=k==="flyby",plane=k==="plane";
  const origin=flyby?210:146;
  const vector=v=>[240+Math.cos(project(v))*124,origin-Math.sin(project(v))*124];
  const [x,y]=vector(amount),[tx,ty]=vector(goal);
  const radius=k==="insert"?125+(amount-goal)*65:124;
  const orbit=(rx,angle)=>`<ellipse cx="240" cy="146" rx="${rx}" ry="80" transform="rotate(${-angle} 240 146)"/>`;
  const turn=plane?amount:0;
  const window=k==="insert"?`<path d="M ${240-radius*.86} 105 A ${radius} 80 0 0 0 ${240-radius*.86} 187
    M ${240+radius*.86} 105 A ${radius} 80 0 0 1 ${240+radius*.86} 187" stroke="#51fdd7" stroke-width="8" opacity=".55" fill="none"/>`:"";
  const route=flyby?`<path d="M20 210 L190 210 Q240 210 ${x} ${y}"/>`:orbit(radius,turn);
  const message=a.burn?"MANEUVER IN PROGRESS":ok?"WINDOW OPEN":k==="insert"&&Math.abs(amount-goal)<.09?
    "WAIT FOR GREEN ARC":"DRAG THE VECTOR";
  const chart=$("trajectory");
  // Keep the actual orbital path in the DOM while the marker travels along it.
  const key=[amount,message].join("/");
  if(chart.dataset.route!==key) {
    chart.dataset.route=key;
    chart.innerHTML=`
      <g stroke="#6b9cbf" stroke-dasharray="4 5" fill="none">${flyby?"":orbit(125,plane?goal:0)}</g>
      <g stroke="${color}" stroke-width="2" fill="none">${route}</g>${window}
      <circle cx="240" cy="146" r="39" fill="#357baf"/><path d="M205 136q32 22 70 0" fill="none" stroke="#7dc0ef" stroke-width="9"/>
      <circle cx="${tx}" cy="${ty}" r="14" stroke="#51fdd7" stroke-width="3" fill="#51fdd725"/>
      <path d="M240 ${origin} L${x} ${y}" stroke="${color}" stroke-width="3" stroke-dasharray="5 4"/>
      <circle cx="${x}" cy="${y}" r="8" fill="${color}"/>
      <circle id="shipDot" r="6" fill="#fff" transform="rotate(${-turn} 240 146)"/>
      <text x="240" y="283" fill="${color}" text-anchor="middle" font-size="14">${message}</text>`;
  }
  const marker=$("shipDot");
  const t=a.burn?(a.burn-1)/1.45:0;
  const u=1-t;
  const sx=flyby?(a.burn?190*u*u+480*u*t+x*t*t:20+170*Math.min(1,a.t)):240+radius*Math.cos(phase+t*3);
  const sy=flyby?210+(y-210)*t*t:146+80*Math.sin(phase+t*3);
  marker.setAttribute("cx",sx);
  marker.setAttribute("cy",sy);
  return data.text;
}
export function operationUI(a) {
  const k=a.kind;
  return `<section class="opHud"><small>${a.assist?"Guided demonstration":"Mission control"}</small>
    <strong id="objective"></strong><sub id="opFeedback"></sub></section>
    ${orbital.includes(k)?'<svg id="trajectory" viewBox="0 0 480 290" aria-label="Projected path and velocity vector"></svg>':""}
    ${["power","thermal"].includes(k)?'<div class="opGauges"><small id="systemLabel"></small><progress id="systemBar" max="100"></progress><small id="scienceLabel"></small><progress id="scienceBar" max="100"></progress></div>':""}
    <footer class="opControls" id="opControls">${controls(a)}</footer>`;
}

function bindSliders(a,k,changed=()=>{}) {
  const inputs=[...document.querySelectorAll("[data-tune]")];
  function sync() {
    for(const input of inputs) {
      const key=input.dataset.tune;
      input.value=a[key];$("read-"+key).textContent=a[key];
    }
  }
  for(const input of inputs) input.oninput=()=>{
    if(a.burn) return sync();
    const key=input.dataset.tune;
    if(k==="power") tunePower(a,key,+input.value);
    else a[key]=+input.value;
    sync();
    changed();
  };
  return sync;
}

export function bindPreview(settings,kind) {
  const update=()=>{$("forecast").textContent=preview(settings);};
  bindSliders(settings,kind,update);
  update();
}

export function bindOperation(a,view,finish) {
  const k=a.kind;
  const sync=bindSliders(a,k);
  for(const button of document.querySelectorAll("[data-hold]")) {
    const name=button.dataset.hold;
    if(name==="action") button.onclick=()=>{if(!a.burn) interact(a);};
    else {
      button.onpointerdown=e=>{button.setPointerCapture(e.pointerId);a.pressed.add(name);};
      button.onlostpointercapture=button.onpointerup=button.onpointercancel=()=>a.pressed.delete(name);
    }
  }
  if(orbital.includes(k)) {
    const chart=$("trajectory");
    const drag=e=>{
      if(a.burn) return;
      const rect=chart.getBoundingClientRect();
      const x=(e.clientX-rect.left)/rect.width*480-240,y=(k==="flyby"?210:146)-(e.clientY-rect.top)/rect.height*290;
      const theta=clamp(Math.atan2(y,x)*180/Math.PI,0,155);
      if(k==="insert") a.speed=Math.round(clamp(6.6+theta/65,6.6,8.6)*20)/20;
      else if(k==="reserve") a.percent=Math.round(clamp(theta/2,20,70));
      else a.angle=Math.round(clamp(k==="plane"?theta:35/Math.tan(theta*Math.PI/360),10,95));
      sync();
    };
    chart.onpointerdown=e=>{chart.setPointerCapture(e.pointerId);drag(e);};
    chart.onpointermove=e=>{if(chart.hasPointerCapture(e.pointerId))drag(e);};
  }
  a.frame=dt=>{
    for(const [key,code] of [["left","KeyA"],["right","KeyD"],["up","KeyW"],["down","KeyS"]]) {
      if(view.keys.has(code)) a.pressed.add(key);
      else if(!document.querySelector(`[data-hold="${key}"]:active`)) a.pressed.delete(key);
    }
    updateActivity(a,dt);
    if(a.done||a.failed) {finish(a);return;}
    if(a.assist) sync();
    let text="";
    if(orbital.includes(k)) text=trajectory(a);
    else if(k==="moon"||k==="rescue"||k==="dock") {
      text=`${Math.max(0,a.y).toFixed(1)} m · ${(-a.vy).toFixed(1)} m/s closing · ${Math.abs(a.tx-a.x).toFixed(1)} m ${a.x<a.tx?"→":"←"} · ${Math.round(a.fuel)}% fuel`;
    } else if(k==="entry") text=`${Math.max(0,Math.ceil(20-a.t))} s left · Shield ${Math.round(a.heat)}% · Descent ${Math.round(a.score)}%`;
    else if(k==="venus") text=`${Math.round(a.y)} m · ${-a.vy.toFixed(1)} m/s · ${a.load.toFixed(1)} kPa · ${a.shield?"Chute open":a.load<=12?"Deploy now":"Wait for 12 kPa"}`;
    else if(k==="thermal"||k==="power") {
      const thermal=k==="thermal";
      text=thermal?`${Math.ceil(15-a.t)} s left · Radiator ${a.shield?"open":"closed"}`:`${Math.ceil(18-a.t)} s left · Science ${100-a.throttle-a.cool} W`;
      $("systemLabel").textContent=`${thermal?"Heat · max 100":"Cabin · hold 30 to 85"} · ${Math.round(a.heat)}%`;
      $("systemBar").value=a.heat;
      $("scienceLabel").textContent=`${thermal?"Thrust":"Data"} · ${Math.floor(a.score)} / ${thermal?800:100}`;
      $("scienceBar").value=a.score/(thermal?8:1);
    } else {
      text=`Samples ${a.count} / 3 · ${Math.abs(a.tx-a.x).toFixed(1)} m ${a.x<a.tx?"→":"←"} ${k==="titan"?`· ${a.y.toFixed(1)} / ${a.ty} m high`:""}`;
    }
    $("objective").textContent=text;
    $("opFeedback").textContent=a.feedback||(["mars","europa"].includes(k)?"A / D to drive · Stop near the marker to sample":
      k==="titan"?"A / D to steer · W / S for vertical control":surface.includes(k)?"A / D to steer · Hold W to brake":activities[k][1]);
  };
}
