import {available, hardware, missions, parts} from "./expedition.js";
import {icon} from "./icons.js";

// Browser and solver use the same option IDs. Each slot has an implicit stock configuration.
export function inventory(catalog,save) {
  const items=new Map();
  for(const [slot,group] of Object.entries(catalog)) {
    group.items.forEach((item,index)=>{
      const reward=hardware.find(i=>parts[i][3]===item.id);
      const locked=reward!==undefined && !available(save,reward);
      const unlock=locked ? missions.find(m=>m.reward===reward).name : null;
      items.set(item.id,{...item,index,slot,unlock});
    });
  }
  return items;
}

export function replaceItem(items,current,id,target) {
  const item=items.get(id);
  if(!item || item.unlock || item.slot!==target) return current;
  const next=new Set(current.filter(key=>items.get(key)?.slot!==target));
  next.add(id);
  // Stable ordering makes comparisons independent of the order of assembly.
  return [...items.keys()].filter(key=>next.has(key));
}

const $=id=>document.getElementById(id);
const grip='<i class="grip" aria-hidden="true"></i>';
const swatches=["#71d9ff","#ffc367","#b79efa"];
export const tint=item=>swatches[item.index];

function tile(item,group,selected) {
  const lock=item.unlock ? "Unlock at "+item.unlock : "";
  return `<button class="component ${selected?"chosen":""}" data-item="${item.id}" style="--tint:${tint(item)}"
      aria-pressed="${selected}" ${lock?"disabled":""}>
    <span class="mini">${icon(group.icon)}</span>
    <span>${item.name}<sub>${item.detail}</sub>${lock?`<small>${lock}</small>`:""}</span>
    ${lock?icon("lock"):selected?icon("check"):grip}</button>`;
}

export function trayMarkup(catalog) {
  const options=Object.entries(catalog).map(([slot,group])=>`<option value="${slot}">${group.name}</option>`).join("");
  return `<div class="inventory" id="inventory">
    <select id="category" aria-label="Filter hardware"><option value="">All hardware</option>${options}</select>
    <div class="trayHint">Drag a grip to the engine or tap to fit.</div>
    <div id="items"></div></div>`;
}

export function mountTray({catalog,items,selected,change,notify,showTab,busy}) {
  const bench=$("bench");
  let drag=null, prior=null;
  const equipped=slot=>selected().map(id=>items.get(id)).find(item=>item.slot===slot);
  const mobile=()=>matchMedia("(max-width: 850px) and (min-height: 551px)").matches;
  function paint() {
    const filter=$("category").value;
    const groups=Object.entries(catalog);
    $("items").innerHTML=groups.filter(([slot])=>!filter || slot===filter).map(([slot,group])=>
      `<h4>${group.name}</h4>${group.items.map(({id})=>tile(items.get(id), group,selected().includes(id))).join("")}
        ${filter?`<p class="trayNote">${group.tip}</p>`:""}`).join("");
    $("sockets").innerHTML=groups.map(([slot,group])=>{
      const part=equipped(slot);
      return `<div class="socket ${part?"occupied":""}" data-socket="${slot}" style="--tint:${part?tint(part):"#7b9cbd"}">
        <button class="chooseSlot" title="Browse ${group.name}" data-filter="${slot}">
          <span class="mini">${icon(group.icon)}</span><span>${group.slot}<sub>${part?part.name:group.stock}</sub></span>
        </button>
        ${part?`<button class="removeItem" aria-label="Remove ${part.name}" data-remove="${slot}">${icon("close")}</button>`
          :`<span class="stock">Stock</span>`}</div>`;
    }).join("");
    $("fittedCount").textContent=selected().length+" / "+groups.length;
    $("undoPart").disabled=!prior || busy();
    $("stockParts").disabled=!selected().length || busy();
    $("items").inert=$("sockets").inert=busy();
  }

  function commit(next,message) {
    prior=selected().slice();
    change(next);
    paint();
    notify(message);
  }

  function fit(id,target) {
    const part=items.get(id);
    if(busy() || !part || part.unlock) return;
    const current=selected();
    const next=replaceItem(items,current,id,target);
    if(next===current) {
      notify("Choose the "+catalog[part.slot].slot.toLowerCase()+" slot or drop onto the engine.");
      return;
    }
    const old=equipped(target);
    if(old?.id===id) { notify(part.name+" already fitted");return; }
    commit(next,old?old.name+" → "+part.name:part.name+" fitted");
  }

  function filter(slot) {
    $("category").value=slot;
    showTab("tray");
    paint();
    $("items").scrollTop=0;
  }
  $("category").onchange=e=>filter(e.target.value);
  bench.addEventListener("click",e=>{
    const button=e.target.closest("button");
    if(!button || button.disabled || busy()) return;
    const {item,remove,filter:slot,tab}=button.dataset;
    if(tab) showTab(tab);
    if(item && !button.dataset.moved) fit(item,items.get(item).slot);
    if(slot) filter(slot);
    if(remove) commit(selected().filter(id=>items.get(id).slot!==remove),catalog[remove].slot+" restored to stock");
    if(button.id==="stockParts") commit([],"Stock hardware restored");
    if(button.id==="undoPart" && prior) {
      change(prior);
      prior=null;
      paint();
      notify("Hardware change undone");
    }
  });

  function locate(e) {
    const el=document.elementFromPoint(e.clientX,e.clientY);
    const socket=el?.closest("[data-socket]");
    const model=$("engineTarget").getBoundingClientRect();
    const inside=e.clientX>=model.left && e.clientX<=model.right && e.clientY>=model.top && e.clientY<=model.bottom;
    return socket?.dataset.socket || (inside && el===$("scene") ? drag.part.slot : null);
  }

  bench.addEventListener("pointerdown",e=>{
    const card=e.target.closest("[data-item]");
    if(!card || card.disabled || busy() || e.button!==0 || drag) return;
    if(e.pointerType==="touch" && !e.target.closest(".mini,.grip")) return;
    card.setPointerCapture(e.pointerId);
    drag={card,part:items.get(card.dataset.item),x:e.clientX,y:e.clientY,pointer:e.pointerId};
  });
  bench.addEventListener("pointermove",e=>{
    if(!drag || e.pointerId!==drag.pointer) return;
    const {card,part,x,y}=drag;
    if(!drag.ghost && Math.hypot(e.clientX-x,e.clientY-y)>7) {
      if(!mobile()) showTab("fitted");
      $("toast").classList.remove("show");
      drag.ghost=card.cloneNode(true);
      drag.ghost.classList.add("floatingPart");
      document.body.append(drag.ghost);
      $("engineTarget").classList.add("receiving");
      $("dropHint").textContent="Fit "+part.name;
      drag.socket=bench.querySelector('[data-socket="'+part.slot+'"]');
      drag.socket.classList.add("receiving");
      if(!mobile()) drag.socket.scrollIntoView({block:"nearest"});
    }
    if(!drag.ghost) return;
    drag.ghost.style.left=e.clientX+"px";
    drag.ghost.style.top=e.clientY+"px";
    drag.ghost.classList.toggle("valid",locate(e)===part.slot);
  });

  function finish(e) {
    if(!drag || e.pointerId!==drag.pointer) return;
    const {ghost,card,socket,part}=drag;
    const target=ghost && locate(e);
    drag=null;
    if(!ghost) return;
    card.dataset.moved="true";
    setTimeout(()=>delete card.dataset.moved,300);
    ghost.remove();
    socket.classList.remove("receiving");
    $("engineTarget")?.classList.remove("receiving");
    if(e.type==="pointerup") fit(part.id,target);
  }
  bench.addEventListener("pointerup",finish);
  bench.addEventListener("pointercancel",finish);
  bench.addEventListener("lostpointercapture",finish);
  paint();
  return {paint};
}
