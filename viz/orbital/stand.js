import {faults,diagnose} from "./program.js";
import {cutaway} from "./section.js";
import {hardware, parts, ready} from "./expedition.js";
import {inventory, mountTray, trayMarkup} from "./hardware.js";

const defaults={fuel:"methane",altitude:0,ratio:8,fuelValve:100,oxygenValve:100,cooling:true};
const metrics=[
  ["thrust","Thrust","kN",2], ["isp","Specific impulse","s",1], ["chamber","Chamber gas","K",0],
  ["wall","Peak wall","K",0], ["pressure","Chamber","bar",2], ["pump","Pump power","kW",1],
  ["of","O/F ratio","",2], ["flow","Mass flow","kg/s",2], ["ambient","Ambient","kPa",3],
  ["exit","Exit pressure","kPa",2], ["impulse","Total impulse","kN·s",2], ["ratio","Exit / throat","",1],
  ["wallLimit","Wall limit","K",0], ["coolantDrop","Coolant Δp","bar",2],
];
const $=id=>document.getElementById(id);

function graph(result,previous) {
  const {time,trace}=result;
  const reference=previous?.trace||[];
  const high=Math.max(1,...trace,...reference), low=Math.min(0,...trace,...reference);
  const baseline=reference.map((v,i)=>[16+previous.time[i]/previous.time.at(-1)*326,92-78*(v-low)/(high-low)].join(",")).join(" ");
  const points=time.map((t,i)=>[16+t/time.at(-1)*326,92-78*(trace[i]-low)/(high-low)]);
  const d=points.map(p=>p.join(",")).join(" ");
  return `<div class="plotTitle">Thrust · kN <span>Peak ${high.toFixed(2)}</span></div>
    <svg viewBox="0 0 360 118" class="trace" role="img" aria-label="Thrust over the simulated burn">
      <path d="M16 14H342 M16 53H342 M16 92H342" stroke="#456280" fill="none" stroke-dasharray="4 4"/>
      <polygon points="16,92 ${d} 342,92" fill="#48d9f521"/>
      <polyline points="${baseline}" stroke="#ffb566" stroke-width="2" stroke-dasharray="5 4" fill="none"/>
      <polyline points="${d}" stroke="#60edff" stroke-width="2.5" fill="none"/>
      <g fill="#b6d2ed" font-size="13"><text x="12" y="110">0 s</text><text x="308" y="110">${time.at(-1)} s</text></g>
    </svg>`;
}

function summary(s,items) {
  const options=s.upgrades.map(id=>items.get(id).name);
  return `${s.fuel} · ${s.altitude} km · fuel ${s.fuelValve}% · oxygen ${s.oxygenValve}% · base ratio ${s.ratio} · ${s.cooling?"regen":"uncooled"} · ${options.join(", ")||"stock"}`;
}

function report(run,previous,items,catalog) {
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
    if(changed.includes("upgrades")) {
      const ids=[...baseline.upgrades,...run.settings.upgrades].filter(id=>baseline.upgrades.includes(id)!==run.settings.upgrades.includes(id));
      const slots=new Set(ids.map(id=>items.get(id).slot));
      if(slots.size===1) insight=catalog[items.get(ids[0]).slot].tip;
      else changed.push("multiple");
    }
    if(changed.length>1) insight="Several settings changed. Repeat with one change to isolate its effect.";
    else if(changed[0]==="altitude") insight="As ambient pressure falls, the pressure term in thrust rises. Compare exit pressure and ambient pressure below.";
    else if(changed[0]==="cooling") insight="The jacket transfers heat from the chamber wall into the fuel. Compare peak wall temperatures.";
    else if(changed[0]==="ratio") insight="Changing exit area also changes exit pressure. Look for a pressure close to ambient.";
    else if(changed[0]?.endsWith("Valve")) insight="Check O/F and chamber temperature together. The hottest mixture need not give the highest specific impulse.";
  }
  const diagnostics=[];
  if(values.wall>values.wallLimit) diagnostics.push("Overheating · wall above material limit. Check cooling or try a different liner.");
  if(values.exit<values.ambient*.6) diagnostics.push("Overexpanded · try a smaller bell at this pressure.");
  if(values.pressure<30) diagnostics.push("Low chamber pressure · compare your valves and feed pressure with stock.");
  if(values.pump>110) diagnostics.push("High pump demand · compare bearing efficiency at the same settings.");
  return `<button class="primary" id="applyTest">Apply to rocket</button>
    <sub>Launch ${(run.flight.thrust/1000).toFixed(2)} kN · Vacuum ${run.flight.vacIsp.toFixed(1)} s Isp</sub>
    ${run.diagnosis?`<p class="diagnostic">${run.diagnosis}</p>`:""}
    ${run.outcome?`<p class="diagnostic">${run.outcome}</p>`:""}
    <small>Settled burn · ${run.settings.altitude} km</small><h3>${regime}</h3>
    ${graph(run,previous)}
    ${previous?"<sub>Blue · current burn &nbsp; Orange · reference burn</sub>":""}
    <p class="diagnostic">${diagnostics.join(" ")||"Nominal · no wall, pressure or pump alerts at this test point."}</p>
    ${run.flight.wall>run.flight.limit?'<p class="warning">Launch temperature exceeds the wall limit. Monitor heat in flight.</p>':""}
    ${previous?`<p class="delta">Changes vs. reference · ${summary(previous.settings,items)}</p>`:""}
    ${insight?`<p>${insight}</p>`:""}
    <div class="results">${rows}</div>
    <p>${values.exit>values.ambient?"Exit pressure exceeds ambient. The plume keeps expanding outside the nozzle.":"Outside pressure opposes the exhaust. Compare a smaller area ratio at this altitude."}</p>
    ${warnings.map(w=>`<p class="warning">${w}</p>`).join("")}
    <p>Tested · ${summary(run.settings,items)}</p>`;
}

export function testStand(context) {
  const {save,post,btn,header,stage,catalog,notify}=context;
  let settings, last=null, pending=null, items, tray, target=null;
  const mobile=()=>matchMedia("(max-width: 850px) and (min-height: 551px)").matches;
  function showTab(tab) {
    const bench=$("bench");
    const side=["tray","conditions"].includes(tab)?"left":"right";
    bench.dataset[side]=tab;
    bench.dataset.visible=side;
    bench.querySelectorAll("[data-tab]").forEach(button=>{
      const active=[bench.dataset.left,bench.dataset.right].includes(button.dataset.tab)
        && (!button.closest(".mobileTabs") || button.dataset.tab===bench.dataset[bench.dataset.visible]);
      button.classList.toggle("active",active);
      button.setAttribute("aria-pressed",String(active));
    });
  }
  function read() {
    const s={...defaults};
    for(const key of Object.keys(defaults)) {
      const el=$("bench-"+key);
      s[key]=el.type==="checkbox"?el.checked:el.type==="range"?el.valueAsNumber:el.value;
    }
    s.upgrades=settings.upgrades;
    return s;
  }

  function refresh() {
    settings=read();
    for(const key of ["altitude","fuelValve","oxygenValve","ratio"]) {
      $("out-"+key).textContent=settings[key]+(key==="altitude"?" km":key==="ratio"?"":"%");
    }
    context.view.preview(settings,settings.upgrades.map(id=>items.get(id)));
    $("benchSpec").textContent=settings.fuel+" · "+settings.altitude+" km · base ratio "+settings.ratio;
    const dirty=last && JSON.stringify(settings)!==JSON.stringify(last.settings);
    if($("applyTest")) $("applyTest").disabled=!!dirty||!!pending;
    $("dirty").textContent=dirty ? "Settings changed · run again" : "";
    if(last && !pending) $("status").textContent=(dirty?"Previous":"Burn complete")+" · "+last.values.thrust.toFixed(2)+" kN";
  }

  function open(reset=false,change=null,challenge=-1) {
    items=inventory(catalog,save);
    const custom=save.program.engine?.settings;
    settings=reset ? {...defaults,upgrades:[]} : custom?structuredClone(custom):{...defaults,
      upgrades:hardware.filter(i=>save.fitted[i]).map(i=>parts[i][3])};
    const fault=faults[challenge];
    if(fault) Object.assign(settings,fault.preset);
    if(change) {
      const id=parts[change.i][3],slot=items.get(id).slot;
      settings.upgrades=settings.upgrades.filter(k=>items.get(k).slot!==slot);
      if(change.value) settings.upgrades.push(id);
    }
    const range=(key,name,min,max)=>`<label>${name}<output id="out-${key}"></output>
      <input id="bench-${key}" type="range" min="${min}" max="${max}" value="${settings[key]}"></label>`;
    const tab=(id,label)=>`<button data-tab="${id}">${label}</button>`;
    const tabs=tab("tray","Parts tray")+tab("conditions","Conditions");
    const resultTabs=tab("fitted","Fitted")+tab("results","Results");
    stage("stand",`${header("Combustion lab","build","Engine test stand")}
      <button id="cutQuick">Cutaway</button>
      <div id="engineTarget"><span id="dropHint"></span></div>
      <div class="bench" id="bench" data-left="tray" data-right="fitted" data-visible="left">
      <div class="benchTabs mobileTabs">${tabs}${resultTabs}</div>
      <aside class="setup"><div class="benchTabs">${tabs}</div>
      ${trayMarkup(catalog)}
      <div id="conditions"><small>${ready(save)?"Your engine":"Stock engine preview"}</small>
      <h3>Test conditions</h3>
      ${fault?`<p class="diagnostic">${fault.name} · ${fault.goal} Use methane at sea level.</p>`:""}
      <label>Propellants<select id="bench-fuel"><option value="methane">LOX / Methane</option>
        <option value="hydrogen">LOX / Hydrogen</option><option value="kerosene">LOX / Kerosene</option></select></label>
      ${range("altitude","Earth altitude",0,86)}
      ${range("fuelValve","Fuel valve",55,100)}${range("oxygenValve","Oxygen valve",55,100)}
      ${range("ratio","Base area ratio",3,12)}
      <label><input type="checkbox" id="bench-cooling" ${settings.cooling?"checked":""}> Regenerative cooling</label>
      <label>Predict the next burn<select id="prediction">
        <option value="">No prediction</option><option value="up">Higher thrust than last run</option>
        <option value="down">Lower thrust than last run</option><option value="match">Match pinned curve within 2%</option>
      </select></label>
      <button id="pin" class="wide" ${last?"":"disabled"}>Pin last burn as target</button>
      <p>Change one part, predict its effect, then test fire. Choose Apply to rocket in Results to fly this engine. Altitude only affects the bench test.</p>
      <label>Diagnostics · 1 RP each<select id="faultCase">
        ${faults.map((f,i)=>`<option value="${i}" ${challenge===i?"selected":""}>${f.name}${save.program.diagnosed.includes(i)?" · solved":""}</option>`).join("")}
      </select></label>
      <button class="wide" id="loadCase">Load fault and test</button>
      <p>Replaces the bench setup. Fix the fault and test again. Your rocket stays unchanged until you apply the results.</p>
      ${btn("lab","Full simulator","lab","wide")}</div></aside>
      <aside class="report"><div class="benchTabs">${resultTabs}</div>
        <div id="fitted"><div class="fitTitle"><h3>Test hardware</h3><small id="fittedCount"></small></div>
        <div id="sockets"></div><div class="hardwareActions">
          <button id="undoPart">Undo</button><button id="stockParts">Restore stock</button></div></div>
        <div id="report" aria-live="polite">${last?report(last,null,items,catalog):intro()}</div>
      </aside></div>
      <footer><div><small id="dirty"></small><strong id="status">Ready for ignition</strong><sub id="benchSpec"></sub></div><div class="spacer"></div>
      ${btn("resetStand","Reset","orbit","quiet")}${btn("fire","Test fire","rocket","primary")}</footer>`);
    showTab("tray");
    tray=mountTray({catalog,items,selected:()=>settings.upgrades,notify,showTab,busy:()=>!!pending,
      change:upgrades=>{
        settings={...settings,upgrades};
        refresh();
        if(!mobile()) showTab("fitted");
      }});
    $("bench-fuel").value=settings.fuel;
    $("conditions").oninput=refresh;
    $("cutQuick").onclick=()=>cutaway(context.panel,settings,JSON.stringify(settings)===JSON.stringify(last?.settings)?last:null);
    $("loadCase").onclick=()=>{
      open(true,null,+$("faultCase").value);
      showTab("conditions");
      fire();
    };
    $("bench").dataset.challenge=challenge;
    $("pin").onclick=()=>{
      target=last;
      $("prediction").value="match";
      notify("Target pinned · change the setup and match its thrust curve");
    };
    $("report").onclick=e=>{
      if(e.target.id==="applyTest"&&!pending&&last) context.apply(last);
    };
    refresh();
    if(pending) busy(true);
  }

  function busy(active) {
    document.querySelectorAll(".setup input,.setup select,[data-action=fire],[data-action=resetStand]")
      .forEach(el=>el.disabled=active);
    tray.paint();
    $("loadCase").disabled=active;
    $("pin").disabled=active||!last;
    if($("applyTest")) $("applyTest").disabled=active || JSON.stringify(settings)!==JSON.stringify(last?.settings);
    $("status").textContent=active?"Simulating burn…":"Ready for ignition";
  }

  function fire() {
    if(pending) return;
    const id=Date.now().toString(36);
    const guess=$("prediction").value;
    if(guess && (!last||guess==="match"&&!target)) {
      notify(guess==="match"?"First pin a reference burn in Conditions.":"First run a baseline with No prediction.");
      return;
    }
    pending={id,settings:read(),guess,challenge:+$("bench").dataset.challenge};
    busy(true);
    post("streamlit:setComponentValue",{value:{type:"fire",...pending},dataType:"json"});
    setTimeout(()=>{if(pending?.id===id) finish({id,error:"The lab did not respond. Check the Streamlit connection and retry."});},15000);
  }

  function finish(result) {
    if(!pending || result?.id!==pending.id) return;
    const {settings:tested,guess,challenge}=pending;
    pending=null;
    if(!$("report")) return;
    busy(false);
    if(result.error) {
      $("status").textContent=result.error;
      return;
    }
    const run={...result,settings:tested};
    if(faults[challenge]) {
      run.diagnosis=diagnose(save.program,challenge,run);
      context.persist();
      if(save.program.diagnosed.includes(challenge)) {
        $("faultCase").options[challenge].textContent=faults[challenge].name+" · solved";
      }
    }
    const reference=guess==="match"?target:last;
    if(guess && reference) {
      const delta=run.values.thrust-reference.values.thrust;
      const error=Math.sqrt(run.trace.reduce((sum,v,i)=>sum+(v-reference.trace[i])**2,0)/run.trace.length);
      const percent=100*error/Math.max(.01,...reference.trace);
      const different=JSON.stringify(tested)!==JSON.stringify(reference.settings);
      const ok=guess==="match"?percent<=2&&different:guess==="up"?delta>.001:delta<-.001;
      run.outcome=(ok?"Prediction correct! ":"Try again. ")+(guess==="match"?
        `Curve error ${percent.toFixed(2)}% of peak. Match within 2% using a different setup.`:
        `Thrust changed by ${delta.toFixed(3)} kN.`);
      if(ok) context.prediction();
    }
    $("pin").disabled=false;
    $("report").innerHTML=report(run,reference,items,catalog);
    showTab("results");
    $("report").scrollTop=0;
    last=run;
    refresh();
    context.view.replay(run);
  }

  window.addEventListener("message",e=>{
    if(e.source===parent && e.data?.type==="streamlit:render") finish(e.data.args?.stand);
  });
  return {open,fire,clear(){last=settings=pending=target=null;}};
}

function intro() {
  return `<small>Experiment 01</small><h3>From sea level to space</h3>
    <p>Open Conditions to adjust altitude and propellants. Run a baseline burn. Raise altitude to 30 km and repeat with the same hardware. How does thrust change?</p>
    <p class="equation">F = ṁvₐₓ + (pₑ − pₐ)Aₑ</p>
    <p>The first term is axial momentum flow. The second measures the effect of exit pressure versus outside air pressure.</p>
    <small>Experiment 02</small><h3>Heat management</h3>
    <p>Compare peak wall temperature with cooling on and off. Then change one valve to see how the mixture affects gas temperature.</p>
    <p>Each run uses the lab’s transient model for one chemical engine. It assumes equilibrium combustion and a standard Earth atmosphere, with vacuum at 86 km.</p>`;
}
