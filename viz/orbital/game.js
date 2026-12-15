import {agency,stars} from "./agency.js";
import {atlas} from "./atlas.js";
import {activity,activities,assignments,itinerary} from "./activities.js";
import {briefings,briefingText,prepare} from "./briefings.js";
import {bindOperation,bindPreview,controls,operationUI} from "./console.js";
import {newProgram,contracts,vehicleStats,fitTest,debrief,rank} from "./program.js";
import {newFlight,attachInstruments,instrumentPanel,engineSound} from "./systems.js";
import {inventory,tint} from "./hardware.js";
import {crossing} from "./crossing.js";
import {testStand} from "./stand.js";
import {attempt, available, canFly, fit, hardware, loadProgress, missions, mount, parts, ready, required, unlocked, worlds} from "./expedition.js";
import {icon} from "./icons.js";

const $ = id => document.getElementById(id);
const screen=$("screen"), dialog=$("dialog"), canvas=$("scene");
const storageKey="orbital-frontier:v1";
let storage=true, save;
let profile;
try { profile=JSON.parse(localStorage.getItem(storageKey));save=loadProgress(profile); }
catch { save=loadProgress(); storage=false; }
save.program=newProgram(profile?.program,save.completed);
let flight,operation,plan,wrong=0,precise=true,hum,contract=-1;
let mode="menu", sandbox=false, view, audio, toastTimer, current=0, selection, moving, chosen;
let exam, course, upgrades=false;
const nextPart=()=>required.find(i=>!save.fitted[i]);
const pad=n=>String(n).padStart(2,"0");
const btn=(action,label,symbol="",style="")=>`<button class="${style}" data-action="${action}">${symbol?icon(symbol):""}${label}</button>`;
const tool=(action,name,symbol)=>`<button class="tool" title="${name}" aria-label="${name}" data-action="${action}">${icon(symbol)}</button>`;
const post=(type,data)=>parent.postMessage({isStreamlitMessage:true,type,...data},"*");
let ratings={};
const catalog={};
function baseRating(pilot=save) {
  const key=hardware.filter(i=>pilot.fitted[i]).map(i=>parts[i][3]).sort().join(",");
  return ratings[key]||{thrust:17546,isp:278,vacIsp:314,vacuum:19838,wall:759,limit:800,pump:80,drop:4.77};
}

function rating() {
  const data=vehicleStats(save,baseRating());
  const engine=save.program.engine;
  if(engine) {
    const items=inventory(catalog,save);
    data.options={};
    for(const id of engine.settings.upgrades) {
      const part=items.get(id);
      if(part&&!part.unlock) data.options[part.slot]={...part,color:tint(part)};
    }
  }
  return data;
}

function rumble(power) {
  if(!hum&&audio&&power&&save.sound) hum=engineSound(audio);
  hum?.(save.sound?power:0);
}

function discover(index) {
  if(!save.program.discoveries.includes(index)) {
    save.program.discoveries.push(index);persist();toast(worlds[index].name+" recorded in Discoveries");
  }
  if($("visit")) $("visit").hidden=!itinerary[index]&&index!==3;

}
window.addEventListener("message",e=>{
  if(e.source!==parent || e.data?.type!=="streamlit:render" || !e.data.args?.ratings) return;
  ratings=e.data.args.ratings;
  Object.assign(catalog,e.data.args.catalog);
  if(mode==="build") showRating();
});
post("streamlit:componentReady",{apiVersion:1});
post("streamlit:setFrameHeight",{height:Math.max(1,innerHeight)});

function persist() {
  try { localStorage.setItem(storageKey,JSON.stringify(save)); }
  catch {storage=false; toast("Browser storage is unavailable. Keep this tab open to play.");}
}

function beep(success=false) {
  if (!save.sound || !window.AudioContext) return;
  audio??=new AudioContext();
  if(audio.state==="suspended") audio.resume();
  for(const [i,f] of (success ? [440,554,659,880] : [580]).entries()) {
    const oscillator=audio.createOscillator(), volume=audio.createGain();
    const t=audio.currentTime+i*.087;
    oscillator.connect(volume).connect(audio.destination);
    oscillator.frequency.value=f;
    volume.gain.setValueAtTime(.045,t);
    volume.gain.exponentialRampToValueAtTime(.0001,t+(success?.3:.09));
    oscillator.start(t);
    oscillator.stop(t+.35);
  }
}

function toast(message) {
  $("toast").textContent=message;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$("toast").classList.remove("show"),3000);
}

function panel(title,content,kicker="Orbital Frontier") {
  if(["flight","crossing","operation"].includes(mode)) view.pause(true);
  dialog.innerHTML=`${tool("close","Close","close")}<small>${kicker}</small><h2>${title}</h2>${content}`;
  if(!dialog.open) dialog.showModal();
}

function close() {
  dialog.close();
  view?.pause(false);
}
dialog.oncancel=e=>{e.preventDefault();close();};
dialog.onclick=e=>{ if(e.target===dialog && !dialog.matches(":hover")) close(); };

function stage(next,content) {
  cancelMove();
  close();
  $("toast").classList.remove("show");
  mode=next;
  document.body.dataset.page=mode;
  document.body.classList.toggle("still",!save.motion);
  screen.innerHTML=content;
  view?.show(mode,current,sandbox);
}

function menu() {
  sandbox=false;
  const continued=save.fitted.some(Boolean) || save.completed;
  const row=(act,label,symbol,extra="",right="arrow")=>
    `<button data-action="${act}" class="menuBtn ${extra}">${icon(symbol)}<span>${label}</span>${icon(right)}</button>`;
  stage("menu",`
    <div class="skyFX"></div>
    <section class="titleMenu">
      <div class="logo">
        <div class="wings"><i></i><svg viewBox="0 0 40 40" aria-hidden="true"><path d="M20 0 25 14 40 16 28 25 32 40 20 31 8 40 12 25 0 16 15 14Z"/></svg><i></i></div>
        <h1>Orbital<br><em>Frontier</em></h1>
      </div>
      <nav>
        ${row("start",continued?"Continue campaign":"Start campaign","play","primary","next")}
        ${row("sandbox","Sandbox","planet",unlocked(save)?"":"locked",unlocked(save)?"arrow":"lock")}
        ${row("help","How to play","book")}
        ${parent!==window?row("openStand","Combustion lab","lab"):""}
      </nav>
    </section>
    <div class="tools">${tool("sound",save.sound?"Mute sound":"Enable sound",save.sound?"sound":"mute")}
    ${tool("settings","Settings","settings")}${document.fullscreenEnabled?tool("expand","Toggle full screen","expand"):""}</div>
    <div class="saveStatus"><b></b> ${storage?"Autosave on":"Session only"}<span></span>${save.completed} / ${missions.length} missions</div>
  `);
}

function header(title,back,subtitle) {
  return `<header>${tool(back,"Back","back")}<div><small>${subtitle}</small><h2>${title}</h2></div>
    <div class="spacer"></div>${title==="Assembly hangar"?btn("agency","Agency","home","officeButton"):title.endsWith("map")?btn("atlas","Atlas","orbit","officeButton"):""}${btn("help","Help","book","quiet")}${tool("pause","Game menu","pause")}</header>`;
}

async function start(free,lab=false) {
  if(free && !unlocked(save)) {
    panel("Sandbox locked",`<p>Complete all ${missions.length} missions to fly freely between 13 worlds, with unlimited fuel and no quizzes.</p>
      <progress max="${missions.length}" value="${save.completed}"></progress><p>${save.completed} of ${missions.length} missions complete</p>
      ${btn("start","Open hangar","rocket","primary wide")}`,"Free flight");
    return;
  }
  try {
    if(!view) {
      document.body.classList.add("loading");
      const {createView}=await import("./view.js");
      view=createView(canvas,save,arrival,attach,crossingResult,rating,fault,rumble,discover);
    }
  } catch(error) {
    console.error(error);
    panel("Couldn’t start 3D", "<p>Enable WebGL and hardware acceleration in your browser, then try again.</p>");
    return;
  } finally {document.body.classList.remove("loading");}
  sandbox=free;
  upgrades=ready(save);
  if(lab) stand.open();
  else if(free && save.mounted) chart();
  else build();
}

const office=agency({save,panel,persist,build,base:baseRating,notify:toast,dispatch:i=>{
  sandbox=false;contract=i;chosen=contracts[i][1];launch();
}});
const stand=testStand({save,panel,persist,apply:test=>{
  fitTest(save,test);persist();build();toast(ready(save)?"Tested engine applied to your rocket":"Design saved · fit the six base parts to complete assembly");
},prediction:()=>{save.program.predictions++;persist();},get view(){return view;},post,btn,header,stage,catalog,notify:toast});

function build() {
  contract=-1;
  selection=nextPart();
  stage("build",`${header("Assembly hangar","menu",sandbox?"Sandbox":"Campaign")}
    <aside class="tray"></aside>
    <div id="slots"></div>
    <div id="rating" hidden></div>
    <div class="camera">${tool("zoomIn","Zoom in","plus")}${tool("zoomOut","Zoom out","minus")}
      ${tool("recenter","Reset camera","target")}</div>
    <div class="rotate">${btn("stand","Combustion lab","lab","benchButton")}</div>
    <footer id="buildbar"></footer>`);
  renderTray();
}

function showRating() {
  const data=rating();
  $("rating").hidden=!ready(save) || !data;
  if($("rating").hidden) return;
  $("rating").innerHTML=`<small>${save.program.engine?"Lab design":"Sea-level engine"}</small>
    <strong>${(data.thrust/1000).toFixed(2)} kN · ${data.isp.toFixed(0)} s Isp</strong>
    <sub>Thrust / weight · ${data.twr.toFixed(2)}</sub><sub>${data.mass} kg · LOX / ${save.program.engine?.settings.fuel||"methane"}</sub>
    <sub>${data.thermal>1?"High heat · watch throttle":data.twr<=1?"Too heavy for liftoff":rank(save)+" · "+save.program.credits+" cr"}</sub>`;
}

function renderTray() {
  pointToPart(null);
  showRating();
  const tray=document.querySelector(".tray");
  const previous=tray.querySelector(".parts");
  const sameList=previous?.dataset.list===String(upgrades);
  const left=sameList?previous.scrollLeft:0, top=sameList?tray.scrollTop:0;
  const count=required.filter(i=>save.fitted[i]).length;
  const partCard=(i)=>{
    const [name,,detail]=parts[i];
    const locked=!available(save,i), fitted=save.fitted[i];
    return `<button data-part="${i}" class="part ${fitted?"fitted":""} ${locked?"locked":""}" ${locked?"disabled":""}
      aria-label="${name}, ${locked?"locked":fitted?"remove":"fit"}">
      ${view.portrait(i)}<span>${name}<sub>${locked?"Complete "+missions.find(m=>m.reward===i).name:detail}</sub></span>
      ${locked || fitted?icon(locked?"lock":"check"):'<i class="grip" aria-hidden="true"></i>'}</button>`;
  };
  const list=upgrades?missions.map(m=>m.reward):required;
  tray.innerHTML=`<div class="partTabs">
    ${btn("engines","Engine "+count+"/6","",upgrades?"":"active")}
    ${btn("upgrades","Upgrades","",upgrades?"active":"")}</div>
    <div class="parts" data-list="${upgrades}">${list.map(partCard).join("")}</div>`;
  tray.scrollTop=top;
  tray.querySelector(".parts").scrollLeft=left;
  $("slots").innerHTML=required.map(i=>save.fitted[i]?"":`
    <button id="slot${i}" data-slot="${i}" class="slot s${i} ${selection===i?"selected":""}" aria-label="Fit ${parts[i][0]}">
      ${icon("plus")}<span>${parts[i][0]}</span></button>`).join("");
  const action=save.mounted?btn("map",sandbox?"Star map":"Mission map","map","primary")
    :ready(save)?btn("mount",view.portrait(-1)+"Attach engine","","primary attach"):"";
  $("buildbar").innerHTML=`<div><small>${save.mounted?"Launch ready":ready(save)?"Step 2 / 2":"Step 1 / 2"}</small>
    <strong>${save.mounted?"Engine attached":ready(save)?"Drag the engine up or tap Attach":"Drag a part to the rocket or tap to fit"}</strong></div>
    <div class="spacer"></div>${save.mounted?btn("detach","Detach","minus","quiet"):""}${action}`;
  view.sync();
}

function install(i,value=true) {
  if(hardware.includes(i)&&save.program.engine) {
    stand.open(false,{i,value});
    toast("Design changed · test fire and apply to update your rocket");
    return;
  }
  if(!fit(save,i,value)) return;
  persist();
  selection=nextPart();
  view.sync(value?i:-1);
  renderTray();
  beep(value && ready(save));
}

// The preview is separate from the saved build until a valid drop.
function pointToPart(i) {
  view.highlight(i);
  for(const slot of $("slots").children) slot.classList.toggle("target",+slot.dataset.slot===i);
  $("slots").classList.toggle("aiming",i!=null);
}

function inspectCard(e) {
  if(mode!=="build" || moving || e.pointerType==="touch") return;
  const card=e.target.closest("[data-part]");
  if(!card || card.disabled || save.fitted[card.dataset.part]) return;
  if(card.contains(e.relatedTarget)) return;
  const entering=e.type==="pointerover" || e.type==="focusin";
  pointToPart(entering?+card.dataset.part:null);
}
for(const event of ["pointerover","pointerout","focusin","focusout"]) screen.addEventListener(event,inspectCard);

screen.addEventListener("pointerdown",e=>{
  const card=e.target.closest("[data-part],.attach");
  if(!card || card.disabled || e.button!==0 || moving) return;
  const i=card.classList.contains("attach")?-1:+card.dataset.part;
  if(save.fitted[i]) return;
  card.setPointerCapture(e.pointerId);
  moving={card,i,pointer:e.pointerId,x:e.clientX,y:e.clientY};
});

function matchesDrop(e) {
  const target=document.elementFromPoint(e.clientX,e.clientY);
  const slot=target?.closest("[data-slot]");
  if(slot) return +slot.dataset.slot===moving.i;
  return target===canvas && view.overRocket(e.clientX,e.clientY);
}

screen.addEventListener("pointermove",e=>{
  if(!moving || moving.pointer!==e.pointerId) return;
  const {card,i,x,y}=moving;
  if(!moving.ghost && Math.hypot(e.clientX-x,e.clientY-y)>7) {
    moving.ghost=document.createElement("div");
    moving.ghost.className="partGhost";
    moving.ghost.innerHTML=view.portrait(i);
    document.body.append(moving.ghost);
    card.classList.add("lifting");
    $("toast").classList.remove("show");
    pointToPart(i);
  }
  if(moving.ghost) {
    const valid=matchesDrop(e);
    moving.ghost.style.left=e.clientX+"px";
    moving.ghost.style.top=Math.max(e.clientY,104)+"px";
    moving.ghost.classList.toggle("flip",e.clientX>innerWidth-115);
    moving.ghost.classList.toggle("valid",valid);
    view.highlight(i,valid);
  }
});

function cancelMove() {
  if(!moving) return;
  const {ghost,card}=moving;
  moving=null;
  if(!ghost) return;
  ghost.remove();
  card.classList.remove("lifting");
  pointToPart(null);
  card.dataset.dragged="true";
  setTimeout(()=>delete card.dataset.dragged,350);
}

function finishDrag(e) {
  if(!moving || e.pointerId!==moving.pointer) return;
  const {i,ghost}=moving;
  const accepted=ghost && e.type==="pointerup" && matchesDrop(e);
  cancelMove();
  if(!ghost || e.type!=="pointerup") return;
  if(accepted) {
    if(i===-1) attach();
    else install(i);
  } else toast(i<0?"Drop the engine onto the rocket.":"Drop "+parts[i][0]+" onto the rocket or its matching slot.");
}
for(const event of ["pointerup","pointercancel","lostpointercapture"]) screen.addEventListener(event,finishDrag);
window.addEventListener("blur",cancelMove);

function attach() {
  if(!mount(save)) return;
  persist();
  view.sync(-1,true);
  renderTray();
  beep(true);
}

function chart(inFlight=false) {
  if(!inFlight) contract=-1;
  const choices=sandbox?worlds:missions;
  chosen=inFlight?view.destination:sandbox?0:Math.min(save.completed,missions.length-1);
  const nodes=choices.map((world,i)=>{
    const locked=!canFly(save,i,sandbox);
    return `<button data-world="${i}" class="node ${locked?"locked":""}" ${locked?"disabled":""}>
      <div class="globe" id="world${i}"></div>
      <strong>${world.name}</strong>
      <sub>${sandbox?"":locked?icon("lock")+" "+world.tier:i<save.completed?icon("check")+" Cleared":pad(i+1)+" · "+world.tier}</sub>
    </button>`;
  }).join("");
  if(inFlight) {
    panel("Set a course",`<div class="courses">${worlds.map((w,i)=>btn("course-"+i,w.name,"planet",i===chosen?"active":"")).join("")}</div>`,"Sandbox");
    return;
  }
  stage("map",`${header(sandbox?"Star map":"Mission map","build",sandbox?"Sandbox":save.completed+" / "+missions.length+" completed")}
    <section class="chart free ${sandbox?"":"campaign"}">${nodes}</section><footer id="brief"></footer>`);
  selectWorld(chosen);
}

function selectWorld(i) {
  if(!canFly(save,i,sandbox)) return;
  chosen=i;
  document.querySelectorAll(".node").forEach(n=>n.classList.toggle("selected",+n.dataset.world===i));
  $("brief").innerHTML=`<div><small>${sandbox?"Free flight":"Mission "+pad(i+1)+" · "+missions[i].title}</small>
    <strong>${worlds[i].name}${sandbox?"":" · "+(i<save.completed?"Replay "+stars(save.program.stars[i]||1):"Unlock "+parts[missions[i].reward][0])}</strong></div>
    <div class="spacer"></div>${!sandbox && missions[i].gates?`<small class="hazard">${missions[i].field} · Manual</small>`:""}
    ${btn("launch","Launch","rocket","primary")}`;
}

function preflight() {
  const kind=itinerary[chosen];
  if(sandbox || !briefings[kind]) return launch();
  current=chosen;
  stage("quiz",`<section class="quiz panel flightBrief"><small>${worlds[chosen].name} · Mission briefing</small>
    <h2>${activities[kind][0]}</h2>${briefingText(kind)}
    <sub>You can try the controls after arrival, before the timer starts.</sub>
    ${btn("depart","Launch","rocket","primary wide")}${btn("map","Mission map","map","quiet")}</section>`);
}

function launch() {
  plan=null;
  if(contract<0&&!canFly(save,chosen,sandbox)) return;
  if(!save.mounted) return;
  current=chosen;
  wrong=0;precise=true;
  flight=newFlight(vehicleStats(save,baseRating(),contract),current,contract,sandbox);
  flight.motion=save.motion;
  stage("flight",`${header(worlds[current].name,"leave",sandbox?"Sandbox":contract>=0?"Contract":"Mission "+pad(current+1))}
    ${instrumentPanel(flight)}<div id="aim" hidden></div>
    <div id="attitude" hidden><div class="dial"><i></i><b></b></div><small id="bearing"></small></div>
    ${save.fitted[6]?worlds.map((w,i)=>`<span hidden class="marker" data-id="${i}">${w.name}</span>`).join(""):""}
    <div class="readings"><strong id="stage">3</strong><sub id="hud"></sub></div>
    <footer class="controls">
      <div><small>Drag or WASD to steer</small><strong>Hold space to boost</strong></div>
      ${btn("pilot","Pilot","target","active")}${btn("thrust","Thrust","rocket","active")}
      ${btn("boost","Boost","next","primary")}${sandbox?btn("course","Course","map")+'<button id="visit" data-action="visit" hidden>Explore</button>':""}
    </footer>`);
  attachInstruments(flight);
  view.takeoff(flight);
  const boost=document.querySelector('[data-action="boost"]');
  boost.onpointerdown=e=>{ boost.setPointerCapture(e.pointerId);view.keys.add("Space"); };
  boost.onpointerup=boost.onpointercancel=()=>view.keys.delete("Space");
}

function fault(reason) {
  stage("quiz",`<section class="quiz panel"><small>Telemetry · ${flight.stats.mass} kg</small><h2>Flight aborted</h2>
    <p>${reason}</p>${btn("launch","Retry launch","rocket","primary wide")}${btn("stand","Combustion lab","lab","wide")}
    ${btn("build","Modify rocket","settings","quiet")}</section>`);
}

function arrival() {
  if(contract>=0) {briefing();return;}
  if(missions[current]?.gates) {
    stage("quiz",`<section class="quiz panel"><small>Approach · ${worlds[current].name}</small>
      <h2>${missions[current].field}</h2><p>Take manual control. Fly through each turquoise gap before the debris reaches you.</p>
      <p>Use A and D, arrows or swipes. Each move shifts one lane. A collision restarts this crossing.</p>
      ${btn("cross","Begin crossing","rocket","primary wide")}
      ${btn("assist","Slower crossing","orbit","wide")}${btn("map","Mission map","map","quiet")}</section>`);
  } else briefing();
}

function beginCrossing(assist) {
  if(assist) precise=false;
  const m=missions[current];
  course=crossing(m.gates,current,assist,flight.stats.agility*(save.fitted[3]?1.35:1));
  stage("crossing",`${header(m.field,"leave",m.name+" · Manual flight")}
    <div class="gateHud"><small id="gateCount"></small>
    <strong id="gap"></strong><span id="gateTime"></span>
    <div class="lanes"><i class="lane"></i><i class="lane"></i><i class="lane"></i></div></div>
    <footer class="crossControls">${btn("left","Left","back")}
    <strong>A / D · Steer through turquoise</strong>${btn("right","Right","arrow")}</footer>`);
  view.crossing(course);
}

function crossingResult(state) {
  if(state==="clear") {beep(true);briefing();return;}
  precise=false;
  stage("quiz",`<section class="quiz panel"><small>${missions[current].field}</small>
    <h2>Collision</h2><p>You cleared ${course.passed} of ${missions[current].gates.length} gaps. Start your turn earlier to give the ship time to move.</p>
    ${btn("cross","Retry crossing","orbit","primary wide")}${btn("assist","Slower crossing","target","wide")}
    ${btn("map","Mission map","map","quiet")}</section>`);
}

function briefing() {
  const kind=contract>=0?assignments[contract]:itinerary[current];
  if(!kind) {finishTask();return;}
  const [title,detail]=activities[kind];
  const b=briefings[kind];
  if(b) plan=prepare(kind,plan);
  const practice=b?`<p>${b.goal}</p><p>${b.controls}</p>
    <div class="rehearsal"><small>Try the controls · timer paused</small>
    ${controls({...plan,kind})}<output id="forecast" aria-live="polite"></output></div>
    <sub>Begin mission uses these settings. You can still adjust them during flight.</sub>`:"";
  const note=kind==="reserve"?"Budget the upper stage separately. Reach the indicated Δv with at least 12% reserve. Your engine’s vacuum efficiency determines how much propellant you need.":detail;
  stage("quiz",`<section class="quiz panel"><small>${worlds[current].name} · Field assignment</small>
    <h2>${title}</h2>${practice||`<p>${note}</p>`}
    ${btn("operate",kind==="mars"?"Deploy rover":kind==="venus"?"Release probe":"Begin mission","play","primary wide")}
    ${btn("guide","Guided demonstration","book","wide")}<sub>Guided runs earn completion and fuel stars.</sub>
    ${btn("map","Mission map","map","quiet")}</section>`);
  if(b) bindPreview(plan,kind);
}
function operate(assist) {
  const kind=contract>=0?assignments[contract]:itinerary[current];
  operation=activity(kind,flight,assist);
  if(!assist && briefings[kind]) Object.assign(operation,plan);
  stage("operation",header(activities[kind][0],"brief",worlds[current].name)+operationUI(operation));
  bindOperation(operation,view,result=>{
    precise&&=result.precise;
    if(!result.failed) {beep(true);finishTask();return;}
    precise=false;
    stage("quiz",`<section class="panel quiz"><small>${activities[kind][0]}</small><h2>Try again</h2>
      <p>${result.failed}</p>${btn("operate","Retry task","orbit","primary wide")}
      ${btn("guide","Guided demonstration","book","wide")}${btn("brief","Instructions","book","quiet")}</section>`);
  });
  view.operation(operation);
}
function summary(entry) {
  return `<div class="medals">${stars(entry.stars)}<sub>+${entry.credits} cr · +${entry.science} RP · ${Math.round(entry.reserve*100)}% fuel left</sub></div>`;
}
function finishTask() {
  if(!sandbox&&contract<0) {beginQuiz();return;}
  const result=sandbox?null:debrief(save,flight,precise);
  persist();
  stage("reward",`<section class="quiz panel"><small>${worlds[current].name}</small><h2>${sandbox?"Survey complete":"Contract complete"}</h2>
    ${result?summary(result):""}${btn("map",sandbox?"Star map":"Mission map","map","primary wide")}
    ${btn("build","Hangar","home","wide")}</section>`);
}

function beginQuiz() {
  exam=attempt(save,current);
  quiz();
}

function quiz() {
  const m=missions[current], q=exam.question;
  stage("quiz",`<section class="quiz panel"><small>${m.name} · ${m.tier} · ${exam.step+1} / ${m.questions.length}</small>
    <h2 class="question">${q.question}</h2>
    ${q.answers.map((s,i)=>btn("answer-"+i,`<b>${"ABC"[i]}</b>${s}`,"","option")).join("")}
    <details><summary>Show hint</summary><p>${q.hint}</p></details>
    <p role="status" id="feedback"></p>
    ${btn("build","Return to hangar","back","quiet")}</section>`);
}

function check(i) {
  const repeat=save.completed>current;
  const m=missions[current], q=exam.question;
  if(!exam.answer(i)) {
    wrong++;
    document.querySelector('[data-action="answer-'+i+'"]').disabled=true;
    $("feedback").textContent="Try again. "+q.hint;
    return;
  }
  beep(true);
  if(exam.question) {
    stage("quiz",`<section class="quiz panel"><small>${m.name} · Flight science</small>
      <h2>Correct!</h2><p>${q.fact}</p>${btn("next","Engineering question","next","primary wide")}</section>`);
    return;
  }
  const entry=debrief(save,flight,precise,wrong);
  persist();
  const part=parts[m.reward];
  const final=save.completed===missions.length;
  stage("reward",`<section class="quiz panel"><small>${m.name} · Mission complete</small>
    <h2>${repeat?"Flight complete":final?"Campaign complete!":"Correct!"}</h2>
    <p>${q.fact}</p>${summary(entry)}<div class="reward">${icon(part[1])}<div><small>${repeat?"Mission reward":"New part unlocked"}</small>
    <h3>${part[0]}</h3>${part[2]}</div></div>
    ${save.fitted[m.reward]?"":btn("equip","Equip in hangar","plus","primary wide")}
    ${btn(final?"sandbox":"map",final?"Fly in sandbox":"Mission map","planet","wide")}
    ${btn("build","Hangar","back","quiet")}</section>`);
}

function help() {
  if(mode==="operation") {
    if(briefings[operation.kind]) {
      panel(activities[operation.kind][0],briefingText(operation.kind)+btn("close","Resume","play","wide"),"Mission briefing");
      return;
    }
    panel(activities[operation.kind][0],`<p>${activities[operation.kind][1]}</p>
      <p>Use the on-screen controls or WASD. Use the back arrow to see the guided demonstration.</p>${btn("close","Resume","play","wide")}`);
    return;
  }
  if(mode==="stand") {
    panel("Reading a burn",`<p>Drag a tray item onto the engine or its matching slot. A new part replaces the old one. Select a fitted slot to browse alternatives. Open Conditions to adjust altitude and propellants.</p><p><strong>Thrust</strong> is force. Total impulse is the area under the thrust curve. Specific impulse (Isp) measures how much impulse each unit of propellant weight provides.</p>
      <p><strong>O/F</strong> is oxygen flow divided by fuel flow. Changing a valve alters the mix, temperature and pressure together.</p>
      <p><strong>Area ratio</strong> compares exit area to throat area. A larger bell can help in vacuum and lose thrust in dense air.</p>
      <p><strong>Peak wall</strong> is the hottest wall temperature during full flow. Compare it to the chamber gas temperature to see what the jacket does.</p>
      ${btn("lab","Open full simulator","lab","wide")}${btn("close","Return to test","back","quiet")}`,"Combustion lab");
    return;
  }
  panel("How to play",`<ol>
    <li><strong>Build your engine.</strong> Drag a part’s picture to the rocket or its highlighted slot. Green means it fits. You can also tap a part to fit or remove it. Drag the rocket to rotate it. Open the combustion lab to compare hardware, cooling and altitude.</li>
    <li><strong>Attach and launch.</strong> Drag the finished engine up to the hull or tap Attach, open the map and pick a world. Autopilot flies you there.</li>
    <li><strong>Manage your agency.</strong> In the hangar, choose Agency to save designs, buy bodies, research technology and accept contracts. Test fire a lab design and choose Apply to rocket to fly it.</li>
    <li><strong>Watch your gauges.</strong> Adjust pitch at launch to take over staging. Tap Stage after ignition. Coast with thrust off to cool the engine and recharge boost. Cockpit switches the camera.</li>
    <li><strong>Take the controls.</strong> Steer with WASD or drag. Hold space or Boost to speed up. Pilot toggles automatic steering. Thrust toggles power. Press Esc to pause.</li>
    <li><strong>Collect upgrades.</strong> Steer through marked debris fields with A and D. Solve both science questions in orbit, then equip your reward. Complete all ten missions to unlock sandbox and set your own course.</li>
    </ol><p>Flight speeds and distances are scaled for play.</p>${btn("close","Got it","check","primary wide")}`,"Flight manual");
}

function settings() {
  panel("Settings",`${btn("sound","Sound effects · "+(save.sound?"On":"Off"),save.sound?"sound":"mute","wide")}
    ${btn("motion","Ambient motion · "+(save.motion?"On":"Off"),"orbit","wide")}
    <p>${storage?"Progress saves automatically in this browser.":"Progress lasts until you close this game."}</p>
    ${btn("reset","Reset campaign","","quiet")}`);
}

function pause() {
  panel("Game menu",`${btn("close","Resume","play","primary wide")}${btn("help","How to play","book","wide")}
    ${btn("settings","Settings","settings","wide")}${btn("menu","Main menu","home","wide")}`);
}

const actions={
  menu,help,settings,pause,close,build,launch:preflight,depart:launch,
  agency:()=>office(),atlas:()=>atlas({stage,header,save,sandbox,selected:chosen,select:i=>{chart();selectWorld(i);}}),
  visit:()=>{if(view.orbiting>=0) {current=view.orbiting;arrival();}},
  brief:briefing,operate:()=>operate(false),guide:()=>operate(true),
  engines:()=>{upgrades=false;renderTray();},upgrades:()=>{upgrades=true;renderTray();},
  openStand:()=>start(false,true),stand:()=>stand.open(),resetStand:()=>stand.open(true),fire:()=>stand.fire(),
  next:quiz,cross:()=>beginCrossing(false),assist:()=>beginCrossing(true),
  left:()=>course.move(-1),right:()=>course.move(1),
  start:()=>start(false),sandbox:()=>start(true),
  lab:()=>post("streamlit:setComponentValue",{value:"lab",dataType:"json"}),
  sound:()=>{
    save.sound=!save.sound;
    persist();
    if(dialog.open) settings();
    else menu();
  },
  motion:()=>{save.motion=!save.motion;document.body.classList.toggle("still",!save.motion);persist();settings();},
  reset:()=>panel("Reset campaign?",`<p>This removes your rocket, rewards and mission progress from this browser.</p>
    ${btn("erase","Reset progress","","primary wide")}${btn("close","Cancel","","wide")}`),
  erase:()=>{save.program=newProgram();save.completed=save.legacy=0;save.mounted=false;save.fitted.fill(false);stand.clear();persist();menu();},
  expand:async()=>{
    try { if(document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen(); }
    catch {toast("Use your browser’s full screen command.");}
  },
  zoomIn:()=>view.magnify(.12),zoomOut:()=>view.magnify(-.12),recenter:()=>view.home(),
  mount:attach,detach:()=>{save.mounted=false;persist();renderTray();},
  map:()=>chart(),course:()=>chart(true),
  pilot:()=>view.togglePilot(),
  thrust:()=>{if(view.ready) view.toggleThrust();else toast("Flight controls activate in space.");},
  boost:()=>{},
  leave:()=>panel("End flight?",`<p>Your build and completed missions will be saved.</p>
    ${btn("map","Return to map","map","wide")}${btn("close","Keep flying","rocket","primary wide")}`),
  equip:()=>{
    const id=missions[current].reward;
    upgrades=true;
    if(hardware.includes(id)&&save.program.engine) {install(id);return;}
    fit(save,id);persist();build();view.sync(id);toast(parts[id][0]+" equipped");
  },
};

document.addEventListener("click",e=>{
  const button=e.target.closest("button");
  if(!button || button.disabled || button.dataset.dragged) return;
  const {action,part,slot,world}=button.dataset;
  if(part!==undefined) {install(+part,!save.fitted[part]);return;}
  if(slot!==undefined) {install(+slot);return;}
  if(world!==undefined) selectWorld(+world);
  if(action?.startsWith("answer-")) check(+action.slice(7));
  else if(action?.startsWith("course-")) {
    current=+action.slice(7);
    view.setCourse(current);
    if($("visit")) $("visit").hidden=true;
    document.querySelector("header h2").textContent=worlds[current].name;
    close();
  } else actions[action]?.();
  if(action!=="sound" || save.sound) beep();
});

window.addEventListener("keydown",e=>{
  if(dialog.open) return;
  if(e.key==="Escape" && mode!=="menu") {if(moving) cancelMove(); else pause();return;}
  if(mode==="crossing" && ["KeyA","KeyD","ArrowLeft","ArrowRight"].includes(e.code)) {
    e.preventDefault();
    if(!e.repeat) course.move(["KeyA","ArrowLeft"].includes(e.code)?-1:1);
  }
  if(["flight","operation"].includes(mode) && ["KeyA","KeyD","KeyW","KeyS","Space"].includes(e.code)) {
    e.preventDefault();
    view.keys.add(e.code);
  }
});
window.addEventListener("keyup",e=>view?.keys.delete(e.code));
window.addEventListener("blur",()=>view?.keys.clear());
document.addEventListener("visibilitychange",()=>{
  if(document.hidden && ["flight","operation","crossing"].includes(mode) && !dialog.open) pause();
});
menu();
