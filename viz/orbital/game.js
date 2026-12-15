import {answer, canFly, fit, loadProgress, missions, mount, parts, worlds} from "./expedition.js";
import {icon} from "./icons.js";

const $ = id => document.getElementById(id);
const screen=$("screen"), dialog=$("dialog"), canvas=$("scene");
const storageKey="orbital-frontier:v1";
let storage=true, save;
try { save=loadProgress(JSON.parse(localStorage.getItem(storageKey))); }
catch { save=loadProgress(); storage=false; }
let mode="menu", sandbox=false, view, audio, toastTimer, current=0, selection, moving, chosen;
const unlocked=()=>save.completed===missions.length;
const ready=()=>save.fitted.slice(0,3).every(Boolean);
const pad=n=>String(n).padStart(2,"0");
const btn=(action,label,symbol="",style="")=>`<button class="${style}" data-action="${action}">${symbol?icon(symbol):""}${label}</button>`;
const tool=(action,name,symbol)=>`<button class="tool" title="${name}" aria-label="${name}" data-action="${action}">${icon(symbol)}</button>`;
const post=(type,data)=>parent.postMessage({isStreamlitMessage:true,type,...data},"*");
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
  if(mode==="flight") view.pause(true);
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
  close();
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
        ${row("sandbox","Sandbox","planet",unlocked()?"":"locked",unlocked()?"arrow":"lock")}
        ${row("help","How to play","book")}
        ${parent!==window?row("lab","Engine lab","lab"):""}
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

async function start(free) {
  if(free && !unlocked()) {
    panel("Sandbox locked",`<p>Complete all five missions to fly freely between 11 worlds, with unlimited fuel and no quizzes.</p>
      <progress max="5" value="${save.completed}"></progress><p>${save.completed} of 5 missions complete</p>
      ${btn("start","Open hangar","rocket","primary wide")}`,"Free flight");
    return;
  }
  try {
    if(!view) {
      document.body.classList.add("loading");
      const {createView}=await import("./view.js");
      view=createView(canvas,save,quiz,attach);
    }
  } catch(error) {
    console.error(error);
    panel("Couldn’t start 3D", "<p>Enable WebGL and hardware acceleration in your browser, then try again.</p>");
    return;
  } finally {document.body.classList.remove("loading");}
  sandbox=free;
  if(free && save.mounted) chart();
  else build();
}

function build() {
  selection=save.fitted.slice(0,3).indexOf(false);
  stage("build",`${header("Assembly hangar","menu",sandbox?"Sandbox":"Campaign")}
    <aside class="tray"></aside>
    <div id="slots"></div>
    <div class="camera">${tool("zoomIn","Zoom in","plus")}${tool("zoomOut","Zoom out","minus")}
      ${tool("recenter","Reset camera","target")}</div>
    <div class="rotate">${icon("orbit")} Drag to rotate</div>
    <footer id="buildbar"></footer>`);
  renderTray();
}

function renderTray() {
  const count=save.fitted.slice(0,3).filter(Boolean).length;
  const partCard=(i)=>{
    const [name,symbol,detail]=parts[i];
    const locked=i>=save.completed+3, fitted=save.fitted[i];
    return `<button data-part="${i}" class="part ${fitted?"fitted":""} ${locked?"locked":""}" ${locked?"disabled":""}
      aria-label="${name}, ${locked?"locked":fitted?"remove":"fit"}">
      <span class="partIcon">${icon(symbol)}</span><span>${name}<sub>${locked?"Complete "+missions[i-3].name:detail}</sub></span>
      ${icon(locked?"lock":fitted?"check":"plus")}</button>`;
  };
  document.querySelector(".tray").innerHTML=`<h3>Engine parts <b>${count} / 3</b></h3>
    <div class="parts">${[0,1,2].map(partCard).join("")}</div>
    <h3>Upgrades <b>${save.completed} / 5</b></h3><div class="parts">${[3,4,5,6,7].map(partCard).join("")}</div>`;
  $("slots").innerHTML=[0,1,2].map(i=>save.fitted[i]?"":`
    <button id="slot${i}" data-slot="${i}" class="slot s${i} ${selection===i?"selected":""}" aria-label="Fit ${parts[i][0]}">
      ${icon("plus")}<span>${parts[i][0]}</span></button>`).join("");
  const action=save.mounted?btn("map",sandbox?"Star map":"Mission map","map","primary")
    :ready()?btn("mount","Attach engine","rocket","primary attach"):"";
  $("buildbar").innerHTML=`<div><small>${save.mounted?"Launch ready":ready()?"Step 2 / 2":"Step 1 / 2"}</small>
    <strong>${save.mounted?"Engine attached":ready()?"Drag the engine up or tap Attach":"Drag parts onto the rocket or tap to fit"}</strong></div>
    <div class="spacer"></div>${save.mounted?btn("detach","Detach","minus","quiet"):""}${action}`;
  view.sync();
}

function install(i,value=true) {
  if(!fit(save,i,value)) return;
  persist();
  selection=save.fitted.slice(0,3).indexOf(false);
  view.sync(value?i:-1);
  renderTray();
  beep(value && ready());
}

screen.addEventListener("pointerdown",e=>{
  const card=e.target.closest("[data-part],.attach");
  if(!card || card.disabled || e.button!==0) return;
  const i=card.classList.contains("attach")?-1:+card.dataset.part;
  card.setPointerCapture(e.pointerId);
  moving={card,i,x:e.clientX,y:e.clientY};
});
screen.addEventListener("pointermove",e=>{
  if(!moving) return;
  const {card,i,x,y}=moving;
  if(!moving.ghost && Math.hypot(e.clientX-x,e.clientY-y)>7) {
    moving.ghost=card.cloneNode(true);
    moving.ghost.classList.add("ghost");
    document.body.append(moving.ghost);
    $("slot"+i)?.classList.add("target");
    canvas.classList.add("dropping");
  }
  if(moving.ghost) {
    moving.ghost.style.left=e.clientX+"px";
    moving.ghost.style.top=e.clientY+"px";
  }
});

function finishDrag(e) {
  if(!moving) return;
  const {card,i,ghost}=moving;
  moving=null;
  if(!ghost) return;
  ghost.remove();
  canvas.classList.remove("dropping");
  $("slot"+i)?.classList.remove("target");
  card.dataset.dragged="true";
  setTimeout(()=>delete card.dataset.dragged,350);
  if(e.type==="pointercancel") return;
  const target=document.elementFromPoint(e.clientX,e.clientY);
  const slot=target?.closest("[data-slot]");
  const narrow=(innerWidth<=720 || innerWidth/innerHeight<=.75) && innerHeight>550;
  const cx=innerWidth/2+(narrow?0:105),cy=innerHeight/2-(narrow?59:4);
  const onShip=target===canvas && Math.abs(e.clientX-cx)<Math.min(190,innerWidth*.26) && Math.abs(e.clientY-cy)<innerHeight*.42;
  if((slot && +slot.dataset.slot===i) || onShip) {
    if(i===-1) attach();
    else install(i);
  } else toast(i<0?"Drop the engine onto the rocket.":"Drop "+parts[i][0]+" onto the rocket or its matching slot.");
}
screen.addEventListener("pointerup",finishDrag);
screen.addEventListener("pointercancel",finishDrag);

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
      <sub>${sandbox?"":locked?icon("lock")+" Locked":i<save.completed?icon("check")+" Cleared":"Mission "+pad(i+1)}</sub>
    </button>`;
  }).join("");
  if(inFlight) {
    panel("Set a course",`<div class="courses">${worlds.map((w,i)=>btn("course-"+i,w.name,"planet",i===chosen?"active":"")).join("")}</div>`,"Sandbox");
    return;
  }
  stage("map",`${header(sandbox?"Star map":"Mission map","build",sandbox?"Sandbox":save.completed+" / 5 completed")}
    <section class="chart ${sandbox?"free":""}">${nodes}</section><footer id="brief"></footer>`);
  selectWorld(chosen);
}

function selectWorld(i) {
  if(!canFly(save,i,sandbox)) return;
  chosen=i;
  document.querySelectorAll(".node").forEach(n=>n.classList.toggle("selected",+n.dataset.world===i));
  $("brief").innerHTML=`<div><small>${sandbox?"Free flight":"Mission "+pad(i+1)+" · "+missions[i].title}</small>
    <strong>${worlds[i].name}${sandbox?"":" · "+(i<save.completed?"Replay":"Unlock "+parts[3+i][0])}</strong></div>
    <div class="spacer"></div>${btn("launch","Launch","rocket","primary")}`;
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

function quiz() {
  const m=missions[current];
  stage("quiz",`<section class="quiz panel"><small>Mission ${pad(current+1)} · ${m.name} orbit</small>
    <h2>${m.question}</h2>
    ${m.answers.map((s,i)=>btn("answer-"+i,`<b>${"ABC"[i]}</b>${s}`,"","option")).join("")}
    <p role="status" id="feedback">Choose one answer to finish the mission.</p>
    ${btn("build","Return to hangar","back","quiet")}</section>`);
}

function check(i) {
  const repeat=save.completed>current;
  if(!answer(save,current,i)) {
    document.querySelector('[data-action="answer-'+i+'"]').disabled=true;
    $("feedback").textContent="Almost! Try another answer.";
    return;
  }
  persist();
  beep(true);
  const part=parts[3+current];
  stage("reward",`<section class="quiz panel"><small>${worlds[current].name} · Mission complete</small>
    <h2>${repeat?"Flight complete":unlocked()?"Sandbox unlocked!":"Correct!"}</h2>
    <p>${missions[current].fact}</p><div class="reward">${icon(part[1])}<div><small>${repeat?"Mission reward":"New part unlocked"}</small>
    <h3>${part[0]}</h3>${part[2]}</div></div>
    ${save.fitted[current+3]?"":btn("equip","Equip in hangar","plus","primary wide")}
    ${btn(unlocked()?"sandbox":"map",unlocked()?"Fly in sandbox":"Mission map","planet","wide")}
    ${btn("build","Hangar","back","quiet")}</section>`);
}

function help() {
  panel("How to play",`<ol>
    <li><strong>Build your engine.</strong> Drag each part to the rocket or tap it to fit. Tap a fitted part to remove it. Drag the rocket to rotate it.</li>
    <li><strong>Attach and launch.</strong> Drag the finished engine up to the hull or tap Attach, open the map and pick a world. Autopilot flies you there.</li>
    <li><strong>Take the controls.</strong> Steer with WASD or drag. Hold space or Boost to speed up. Pilot toggles automatic steering. Thrust toggles power. Press Esc to pause.</li>
    <li><strong>Collect upgrades.</strong> Answer a quiz in orbit, then equip your reward. Complete five missions to unlock sandbox and set your own course.</li>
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
  erase:()=>{save.completed=0;save.mounted=false;save.fitted.fill(false);persist();menu();},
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
  equip:()=>{fit(save,current+3);persist();build();view.sync(current+3);toast(parts[current+3][0]+" equipped");},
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
  if(e.key==="Escape" && mode!=="menu") {pause();return;}
  if(mode==="flight" && ["KeyA","KeyD","KeyW","KeyS","Space"].includes(e.code)) {
    e.preventDefault();
    view.keys.add(e.code);
  }
});
window.addEventListener("keyup",e=>view?.keys.delete(e.code));
window.addEventListener("blur",()=>view?.keys.clear());
document.addEventListener("visibilitychange",()=>{
  if(document.hidden && mode==="flight" && !dialog.open) pause();
});
menu();
