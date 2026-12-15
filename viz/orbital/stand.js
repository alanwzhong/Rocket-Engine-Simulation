import {available, hardware, missions, parts, ready} from "./expedition.js";

const defaults={fuel:"methane",altitude:0,ratio:8,fuelValve:100,oxygenValve:100,cooling:true};
const metrics=[
  ["thrust","Thrust","kN",2], ["isp","Specific impulse","s",1], ["chamber","Chamber gas","K",0],
  ["wall","Peak wall","K",0], ["pressure","Chamber","bar",2], ["pump","Pump power","kW",1],
  ["of","O/F ratio","",2], ["flow","Mass flow","kg/s",2], ["ambient","Ambient","kPa",3],
  ["exit","Exit pressure","kPa",2], ["impulse","Total impulse","kN·s",2], ["ratio","Exit / throat","",1],
];
const $=id=>document.getElementById(id);

function graph(result) {
  const {time,trace}=result;
  const high=Math.max(1,...trace), low=Math.min(0,...trace);
  const points=time.map((t,i)=>[16+t/time.at(-1)*326,92-78*(trace[i]-low)/(high-low)]);
  const d=points.map(p=>p.join(",")).join(" ");
  return `<div class="plotTitle">Thrust · kN <span>Peak ${high.toFixed(2)}</span></div>
    <svg viewBox="0 0 360 118" class="trace" role="img" aria-label="Thrust over the simulated burn">
      <path d="M16 14H342 M16 53H342 M16 92H342" stroke="#456280" fill="none" stroke-dasharray="4 4"/>
      <polygon points="16,92 ${d} 342,92" fill="#48d9f521"/>
      <polyline points="${d}" stroke="#60edff" stroke-width="2.5" fill="none"/>
      <g fill="#b6d2ed" font-size="13"><text x="12" y="110">0 s</text><text x="308" y="110">${time.at(-1)} s</text></g>
    </svg>`;
}

function summary(s) {
  const options=hardware.filter(i=>s.upgrades.includes(parts[i][3])).map(i=>parts[i][0]);
  return `${s.fuel} · ${s.altitude} km · fuel ${s.fuelValve}% · oxygen ${s.oxygenValve}% · base ratio ${s.ratio} · ${s.cooling?"regen":"uncooled"} · ${options.join(", ")||"stock"}`;
}

function report(run,previous) {
  const {values,regime,warnings}=run;
  const rows=metrics.map(([key,label,unit,decimals])=>{
    const delta=previous ? values[key]-previous.values[key] : 0;
    const change=previous ? `<em>${delta>0?"+":""}${delta.toFixed(decimals)}</em>`:"";
    return `<div><sub>${label}</sub><strong>${values[key].toFixed(decimals)} ${unit}</strong> ${change}</div>`;
  }).join("");
  const baseline=previous?.settings;
  let insight="";
  if(baseline) {
    const changed=Object.keys(baseline).filter(k=>JSON.stringify(baseline[k])!==JSON.stringify(run.settings[k]));
    if(changed.length>1) insight="Several settings changed. Repeat with one change to isolate its effect.";
    else if(changed[0]==="altitude") insight="As ambient pressure falls, the pressure term in thrust rises. Compare exit pressure and ambient pressure below.";
    else if(changed[0]==="cooling") insight="The jacket transfers heat from the chamber wall into the fuel. Compare peak wall temperatures.";
    else if(changed[0]==="ratio") insight="Changing exit area also changes exit pressure. Look for a pressure close to ambient.";
    else if(changed[0]?.endsWith("Valve")) insight="Check O/F and chamber temperature together. The hottest mixture need not give the highest specific impulse.";
  }
  return `<small>Settled burn · ${run.settings.altitude} km</small><h3>${regime}</h3>
    ${graph(run)}
    ${previous?`<p class="delta">Changes vs. previous run · ${summary(previous.settings)}</p>`:""}
    ${insight?`<p>${insight}</p>`:""}
    <div class="results">${rows}</div>
    <p>${values.exit>values.ambient?"Exit pressure exceeds ambient. The plume keeps expanding outside the nozzle.":"Outside pressure opposes the exhaust. Compare a smaller area ratio at this altitude."}</p>
    ${warnings.map(w=>`<p class="warning">${w}</p>`).join("")}
    <p>Tested · ${summary(run.settings)}</p>`;
}

export function testStand(context) {
  const {save,post,btn,header,stage}=context;
  let settings, last=null, pending=null;
  function read() {
    const s={...defaults};
    for(const key of Object.keys(defaults)) {
      const el=$("bench-"+key);
      s[key]=el.type==="checkbox"?el.checked:el.type==="range"?el.valueAsNumber:el.value;
    }
    s.upgrades=hardware.filter(i=>$("test-"+i)?.checked).map(i=>parts[i][3]);
    return s;
  }

  function refresh() {
    settings=read();
    for(const key of ["altitude","fuelValve","oxygenValve","ratio"]) {
      $("out-"+key).textContent=settings[key]+(key==="altitude"?" km":key==="ratio"?"":"%");
    }
    context.view.preview(settings);
    $("dirty").textContent=last && JSON.stringify(settings)!==JSON.stringify(last.settings) ? "Settings changed · run again" : "";
  }

  function open(reset=false) {
    settings=reset ? {...defaults,upgrades:[]} : {...(settings||defaults),
      upgrades:hardware.filter(i=>save.fitted[i]).map(i=>parts[i][3])};
    const range=(key,name,min,max)=>`<label>${name}<output id="out-${key}"></output>
      <input id="bench-${key}" type="range" min="${min}" max="${max}" value="${settings[key]}"></label>`;
    stage("stand",`${header("Combustion lab","build","Engine test stand")}
      <div class="bench">
      <aside class="setup"><small>${ready(save)?"Your engine":"Stock engine preview"}</small>
      <h3>Test conditions</h3>
      <label>Propellants<select id="bench-fuel"><option value="methane">LOX / Methane</option>
        <option value="hydrogen">LOX / Hydrogen</option><option value="kerosene">LOX / Kerosene</option></select></label>
      ${range("altitude","Earth altitude",0,86)}
      ${range("fuelValve","Fuel valve",55,100)}${range("oxygenValve","Oxygen valve",55,100)}
      ${range("ratio","Base area ratio",3,12)}
      <label><input type="checkbox" id="bench-cooling" ${settings.cooling?"checked":""}> Regenerative cooling</label>
      <h3>Test hardware</h3>
      ${hardware.map(i=>`<label title="${parts[i][2]}"><input id="test-${i}" type="checkbox"
         ${settings.upgrades.includes(parts[i][3])?"checked":""} ${available(save,i)?"":"disabled"}> ${parts[i][0]}
         <sub>${available(save,i)?parts[i][2]:"Unlock at "+unlockWorld(i)}</sub></label>`).join("")}
      <p>Test changes stay on the stand. Fit flight parts in the hangar.</p>
      ${btn("lab","Full simulator","lab","wide")}</aside>
      <aside class="report" id="report" aria-live="polite">${last?report(last,null):intro()}</aside></div>
      <footer><div><small id="dirty"></small><strong id="status">Ready for ignition</strong></div><div class="spacer"></div>
      ${btn("resetStand","Reset","orbit","quiet")}${btn("fire","Test fire","rocket","primary")}</footer>`);
    $("bench-fuel").value=settings.fuel;
    document.querySelector(".setup").oninput=refresh;
    refresh();
    if(pending) busy(true);
  }

  function busy(active) {
    document.querySelectorAll(".setup input:not([id^=test]),.setup select,[data-action=fire],[data-action=resetStand]")
      .forEach(el=>el.disabled=active);
    hardware.forEach(i=>$("test-"+i).disabled=active || !available(save,i));
    $("status").textContent=active?"Simulating burn…":"Ready for ignition";
  }

  function fire() {
    if(pending) return;
    const id=Date.now().toString(36);
    pending={id,settings:read()};
    busy(true);
    post("streamlit:setComponentValue",{value:{type:"fire",...pending},dataType:"json"});
    setTimeout(()=>{if(pending?.id===id) finish({id,error:"The lab did not respond. Check the Streamlit connection and retry."});},15000);
  }

  function finish(result) {
    if(!pending || result?.id!==pending.id) return;
    const tested=pending.settings;
    pending=null;
    if(!$("report")) return;
    busy(false);
    if(result.error) {
      $("status").textContent=result.error;
      return;
    }
    const run={...result,settings:tested};
    $("report").innerHTML=report(run,last);
    $("report").scrollTop=0;
    if(innerWidth<=850 && innerHeight>550) $("report").scrollIntoView({block:"start"});
    last=run;
    refresh();
    $("status").textContent="Burn complete · "+result.values.thrust.toFixed(2)+" kN";
    context.view.replay(run);
  }

  window.addEventListener("message",e=>{
    if(e.source===parent && e.data?.type==="streamlit:render") finish(e.data.args?.stand);
  });
  return {open,fire,clear(){last=settings=pending=null;}};
}

function unlockWorld(i) {return missions.find(m=>m.reward===i).name;}

function intro() {
  return `<small>Experiment 01</small><h3>From sea level to space</h3>
    <p>Run a baseline burn. Raise altitude to 30 km and repeat with the same hardware. How does thrust change?</p>
    <p class="equation">F = ṁvₐₓ + (pₑ − pₐ)Aₑ</p>
    <p>The first term is axial momentum flow. The second measures the effect of exit pressure versus outside air pressure.</p>
    <small>Experiment 02</small><h3>Heat management</h3>
    <p>Compare peak wall temperature with cooling on and off. Then change one valve to see how the mixture affects gas temperature.</p>
    <p>Each run uses the lab’s transient model for one chemical engine. It assumes equilibrium combustion and a standard Earth atmosphere, with vacuum at 86 km.</p>`;
}
