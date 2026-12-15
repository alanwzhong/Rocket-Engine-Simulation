import {crossing} from "./crossing.js";
import {testStand} from "./stand.js";
import {attempt, available, canFly, fit, hardware, loadProgress, missions, mount, parts, ready, required, unlocked, worlds} from "./expedition.js";
import {icon} from "./icons.js";

const $ = id => document.getElementById(id);
const screen=$("screen"), dialog=$("dialog"), canvas=$("scene");
const storageKey="orbital-frontier:v1";
let storage=true, save;
try { save=loadProgress(JSON.parse(localStorage.getItem(storageKey))); }
catch { save=loadProgress(); storage=false; }
let mode="menu", sandbox=false, view, audio, toastTimer, current=0, selection, moving, chosen;
let exam, course, upgrades=false;
const nextPart=()=>required.find(i=>!save.fitted[i]);
const pad=n=>String(n).padStart(2,"0");
const btn=(action,label,symbol="",style="")=>`<button class="${style}" data-action="${action}">${symbol?icon(symbol):""}${label}</button>`;
const tool=(action,name,symbol)=>`<button class="tool" title="${name}" aria-label="${name}" data-action="${action}">${icon(symbol)}</button>`;
const post=(type,data)=>parent.postMessage({isStreamlitMessage:true,type,...data},"*");
let ratings={};
const catalog={};
function rating() {
  const key=hardware.filter(i=>save.fitted[i]).map(i=>parts[i][3]).sort().join(",");
  return ratings[key];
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
  if(mode==="flight" || mode==="crossing") view.pause(true);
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
    <div class="spacer"></div>${btn("help","Help","book","quiet")}${tool("pause","Game menu","pause")}</header>`;
}

async function start(free,lab=false) {
  if(free && !unlocked(save)) {
    panel("Sandbox locked",`<p>Complete all ${missions.length} missions to fly freely between 11 worlds, with unlimited fuel and no quizzes.</p>
      <progress max="${missions.length}" value="${save.completed}"></progress><p>${save.completed} of ${missions.length} missions complete</p>
      ${btn("start","Open hangar","rocket","primary wide")}`,"Free flight");
    return;
  }
  try {
    if(!view) {
      document.body.classList.add("loading");
      const {createView}=await import("./view.js");
      view=createView(canvas,save,arrival,attach,crossingResult,rating);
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

const stand=testStand({save,get view(){return view;},post,btn,header,stage,catalog,notify:toast});

function build() {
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
  $("rating").innerHTML=`<small>Sea-level engine</small>
    <strong>${(data.thrust/1000).toFixed(2)} kN · ${data.isp.toFixed(0)} s Isp</strong>
    <sub>Thrust / weight · ${(data.thrust/9806.65).toFixed(2)}</sub><sub>1,000 kg · LOX / methane</sub>`;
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
    <strong>${worlds[i].name}${sandbox?"":" · "+(i<save.completed?"Replay":"Unlock "+parts[missions[i].reward][0])}</strong></div>
    <div class="spacer"></div>${!sandbox && missions[i].gates?`<small class="hazard">${missions[i].field} · Manual</small>`:""}
    ${btn("launch","Launch","rocket","primary")}`;
}

function launch() {
  if(!canFly(save,chosen,sandbox)) return;
  current=chosen;
  stage("flight",`${header(worlds[current].name,"leave",sandbox?"Sandbox":"Mission "+pad(current+1))}
    <div id="aim" hidden></div>
    <div id="attitude" hidden><div class="dial"><i></i><b></b></div><small id="bearing"></small></div>
    ${save.fitted[6]?worlds.map((w,i)=>`<span hidden class="marker" data-id="${i}">${w.name}</span>`).join(""):""}
    <div class="readings"><strong id="stage">3</strong><sub id="hud"></sub></div>
    <footer class="controls">
      <div><small>Drag or WASD to steer</small><strong>Hold space to boost</strong></div>
      ${btn("pilot","Pilot","target","active")}${btn("thrust","Thrust","rocket","active")}
      ${btn("boost","Boost","next","primary")}${sandbox?btn("course","Course","map"):""}
    </footer>`);
  const boost=document.querySelector('[data-action="boost"]');
  boost.onpointerdown=e=>{ boost.setPointerCapture(e.pointerId);view.keys.add("Space"); };
  boost.onpointerup=boost.onpointercancel=()=>view.keys.delete("Space");
}

function arrival() {
  if(missions[current].gates) {
    stage("quiz",`<section class="quiz panel"><small>Approach · ${worlds[current].name}</small>
      <h2>${missions[current].field}</h2><p>Take manual control. Fly through each turquoise gap before the debris reaches you.</p>
      <p>Use A and D, arrows or swipes. Each move shifts one lane. A collision restarts this crossing.</p>
      ${btn("cross","Begin crossing","rocket","primary wide")}
      ${btn("assist","Slower crossing","orbit","wide")}${btn("map","Mission map","map","quiet")}</section>`);
  } else beginQuiz();
}

function beginCrossing(assist) {
  const m=missions[current];
  course=crossing(m.gates,current,assist);
  stage("crossing",`${header(m.field,"leave",m.name+" · Manual flight")}
    <div class="gateHud"><small id="gateCount"></small>
    <strong id="gap"></strong><span id="gateTime"></span>
    <div class="lanes"><i class="lane"></i><i class="lane"></i><i class="lane"></i></div></div>
    <footer class="crossControls">${btn("left","Left","back")}
    <strong>A / D · Steer through turquoise</strong>${btn("right","Right","arrow")}</footer>`);
  view.crossing(course);
}

function crossingResult(state) {
  if(state==="clear") {beep(true);beginQuiz();return;}
  stage("quiz",`<section class="quiz panel"><small>${missions[current].field}</small>
    <h2>Collision</h2><p>You cleared ${course.passed} of ${missions[current].gates.length} gaps. Start your turn earlier to give the ship time to move.</p>
    ${btn("cross","Retry crossing","orbit","primary wide")}${btn("assist","Slower crossing","target","wide")}
    ${btn("map","Mission map","map","quiet")}</section>`);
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
  persist();
  const part=parts[m.reward];
  const final=save.completed===missions.length;
  stage("reward",`<section class="quiz panel"><small>${m.name} · Mission complete</small>
    <h2>${repeat?"Flight complete":final?"Campaign complete!":"Correct!"}</h2>
    <p>${q.fact}</p><div class="reward">${icon(part[1])}<div><small>${repeat?"Mission reward":"New part unlocked"}</small>
    <h3>${part[0]}</h3>${part[2]}</div></div>
    ${save.fitted[m.reward]?"":btn("equip","Equip in hangar","plus","primary wide")}
    ${btn(final?"sandbox":"map",final?"Fly in sandbox":"Mission map","planet","wide")}
    ${btn("build","Hangar","back","quiet")}</section>`);
}

function help() {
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
  menu,help,settings,pause,close,build,launch,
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
  erase:()=>{save.completed=save.legacy=0;save.mounted=false;save.fitted.fill(false);stand.clear();persist();menu();},
  expand:async()=>{
    try { if(document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen(); }
    catch {toast("Use your browser’s full screen command.");}
  },
  zoomIn:()=>view.magnify(.12),zoomOut:()=>view.magnify(-.12),recenter:()=>view.home(),
  mount:attach,detach:()=>{save.mounted=false;persist();renderTray();},
  map:()=>chart(),course:()=>chart(true),
  pilot:()=>{if(view.ready) view.togglePilot();else toast("Flight controls activate in space.");},
  thrust:()=>{if(view.ready) view.toggleThrust();else toast("Flight controls activate in space.");},
  boost:()=>{},
  leave:()=>panel("End flight?",`<p>Your build and completed missions will be saved.</p>
    ${btn("map","Return to map","map","wide")}${btn("close","Keep flying","rocket","primary wide")}`),
  equip:()=>{const id=missions[current].reward;fit(save,id);persist();upgrades=true;build();view.sync(id);toast(parts[id][0]+" equipped");},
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
  if(mode==="flight" && ["KeyA","KeyD","KeyW","KeyS","Space"].includes(e.code)) {
    e.preventDefault();
    view.keys.add(e.code);
  }
});
window.addEventListener("keyup",e=>view?.keys.delete(e.code));
window.addEventListener("blur",()=>view?.keys.clear());
document.addEventListener("visibilitychange",()=>{
  if(document.hidden && ["flight","crossing"].includes(mode) && !dialog.open) pause();
});
menu();
