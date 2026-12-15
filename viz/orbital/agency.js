import {blueprint,loadDesign,tech,frames,paints,insignia,contracts,facts,research,rank,vehicleStats} from "./program.js";
import {worlds} from "./expedition.js";
const esc=s=>String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll('"',"&quot;");
const tabs=["Designs","Research","Contracts","Logbook","Discoveries"];
const button=(action,label,disabled=false)=>`<button data-office="${action}" ${disabled?"disabled":""}>${label}</button>`;
export const stars=n=>"★".repeat(n)+"☆".repeat(3-n);
const balance=s=>Math.abs(s.balance)<.005?"Centered":Math.round(Math.abs(s.balance)*100)+" cm "+(s.balance>0?"forward":"aft");
const option=(label,key,index)=>`<option value="${index}" ${index===key?"selected":""}>${label}</option>`;

function replay(record) {
  const samples=record.samples;
  const canvas=document.getElementById("replay");
  const ctx=canvas.getContext("2d");
  const slider=document.getElementById("scrub");
  slider.max=samples.length-1;
  const range=Math.max(10,...samples.map(s=>Math.hypot(s[1],s[2],s[3])));
  const start=performance.now();
  let seek=false;
  slider.oninput=()=>{seek=true;draw(performance.now());};
  function draw(now) {
    if(!canvas.isConnected || !canvas.closest("dialog").open) return;
    if(!seek) slider.value=Math.min(samples.length-1,Math.floor((now-start)/65));
    const n=+slider.value;
    const [t,,,,fuel,heat,throttle]=samples[n];
    ctx.fillStyle="#081a31";ctx.fillRect(0,0,600,225);
    ctx.strokeStyle="#193751";ctx.lineWidth=1;
    for(let i=0;i<600;i+=30) {ctx.beginPath();ctx.moveTo(i,0);ctx.lineTo(i,225);ctx.stroke();}
    for(const [k,color] of [[4,"#61e7cf"],[5,"#ff904e"],[6,"#bfadff"]]) {
      ctx.beginPath();ctx.strokeStyle=color;ctx.lineWidth=3;
      samples.forEach((s,i)=>ctx.lineTo(20+560*i/Math.max(samples.length-1,1),205-s[k]*.64));
      ctx.stroke();
    }
    const pos=([,a,b,c])=>[25+Math.hypot(a,b,c)*535/range,64-b*42/range];
    ctx.beginPath();ctx.strokeStyle="#679fc7";
    samples.slice(0,n+1).forEach(s=>ctx.lineTo(...pos(s)));ctx.stroke();
    ctx.save();ctx.translate(...pos(samples[n]));
    ctx.fillStyle=paints[record.paint];ctx.fillRect(-15,-11,10,22);
    ctx.fillStyle="#edf7ff";ctx.fillRect(-14,-7,26,14);ctx.beginPath();ctx.moveTo(12,-7);ctx.lineTo(24,0);ctx.lineTo(12,7);ctx.fill();ctx.restore();
    ctx.fillStyle="#fff";ctx.fillRect(20+560*n/Math.max(samples.length-1,1),122,2,90);
    document.getElementById("sample").textContent=`${t.toFixed(1)} s · Fuel ${fuel}% · Heat ${heat}% · Throttle ${throttle}%`;
    if(!seek && n<samples.length-1) requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
}

export function agency({save,panel,persist,build,dispatch,base,notify}) {
  const stats=design=>{
    const copy={...save,program:{...save.program}};
    if(design) loadDesign(copy,design);
    return vehicleStats(copy,base(copy));
  };
  function show(tab=0,notice="") {
    const p=save.program;
    const s=stats();
    let content="";
    if(tab===0) {
      content=`<div class="spec"><b>${s.mass} kg</b><b>${s.isp.toFixed(1)} s Isp</b><b>${s.twr.toFixed(2)} T/W</b></div>
      <sub>Mass center · ${balance(s)} · Steering ${Math.round(s.agility*100)}% before fins</sub>
      <label>Design name<input type="text" id="designName" maxlength="24" value="${esc(p.name)}"></label>
      <div class="line"><label>Body<select id="frame">${frames.map((name,i)=>option(name+(p.owned.includes(i)?"":" · "+(i*120)+" cr"),p.frame,i)).join("")}</select></label>
      <label>Mission flag<select id="flag">${insignia.map((n,i)=>option(n,p.flag,i)).join("")}</select></label></div>
      <div class="swatches">${paints.map((color,i)=>`<button aria-label="${["Orange","Cyan","Violet","Green","Gold","Rose"][i]} paint" data-paint="${i}" class="${p.paint===i?"chosen":""}" style="background:${color}"></button>`).join("")}</div>
      <sub>Scout is balanced. Freighter carries 35% more fuel. Interceptor is lighter with a smaller tank. Buying a body unlocks it permanently.</sub>
      <div class="line">${button("apply","Apply to ship")}${button("save","Save design",p.designs.length>=12)}</div>
      ${p.engine?`<div class="ledger">Tested · ${esc(p.engine.settings.fuel)} · ${p.engine.settings.upgrades.length} part${p.engine.settings.upgrades.length===1?"":"s"} ${button("stock","Stock engine")}</div>`:""}
      <small>Blueprints · ${p.designs.length} / 12</small>
      ${p.designs.map((d,i)=>{const model=stats(d);return `<div class="ledger"><strong>${esc(d.name)} · ${frames[d.frame]}</strong>
      <sub>${model.mass} kg · ${balance(model)} · ${model.isp.toFixed(1)} s Isp · ${model.twr.toFixed(2)} T/W · ${d.mounted?"Mounted":"In progress"}</sub>
      <div class="line">${button("load-"+i,"Load")}${button("copy-"+i,"Duplicate",p.designs.length>=12)}${button("delete-"+i,"Delete")}</div></div>`;}).join("")}`;
    } else if(tab===1) {
      content=`<p>Earn research points (RP) and credits on flights. Research applies to all designs.</p>`+
        tech.map(([name,rp,cost,parent,detail],i)=>`<div class="ledger"><small>${parent<0?"Flight systems":tech[parent][0]+" →"}</small>
        <strong>${name}</strong><sub>${detail}</sub>${button("tech-"+i,p.tech.includes(i)?"Researched":rp+" RP · "+cost+" cr",
          p.tech.includes(i)||p.science<rp||p.credits<cost||(parent>=0&&!p.tech.includes(parent)))}</div>`).join("");
    } else if(tab===2) {
      content=`<p>Launch a side mission with your mounted rocket. Contracts leave campaign progress intact.</p>`+
        contracts.map(([title,world,brief,reward,payload],i)=>{
          const locked=i===3&&save.completed<3?"Jupiter":i===4&&save.completed<4?"Saturn":"";
          const lean=i===5&&(s.mass>=1050||s.isp<275);
          return `<div class="ledger"><small>${worlds[world].name} · ${payload} kg cargo · ${p.contracts.includes(i)?stars(p.stars["c"+i]):reward+" cr + bonus"}</small>
          <strong>${title}</strong><sub>${brief}</sub>${button("contract-"+i,locked?"Complete "+locked:!save.mounted?"Mount an engine":lean?"Adjust design":"Launch contract",locked||!save.mounted||lean)}</div>`;
        }).join("");
    } else if(tab===3) {
      content=`<small>${p.predictions} correct lab predictions</small><p>Last 20 completed flights. Earn stars for completion, 40% transfer fuel remaining, and a precise mission with no wrong answers or damage.</p>`+
        p.log.map((r,i)=>`<div class="ledger"><small>${esc(r.world)} · ${esc(r.task)} · ${stars(r.stars)}</small><strong>${esc(r.name)}</strong>
          <sub>${r.mass} kg · ${r.isp.toFixed(1)} s Isp · ${Math.round(r.reserve*100)}% fuel left · ${Math.round(r.peak)}% peak heat</sub>
          ${button("replay-"+i,"Flight replay",!r.samples.length)}</div>`).join("");
    } else {
      content=`<p>Complete an expedition or enter orbit in sandbox to record a discovery.</p>`+
        worlds.map((w,i)=>`<div class="ledger"><strong style="color:${w.color}">${w.name}</strong>
        <sub>${p.discoveries.includes(i)||i<save.completed?facts[i]:"Uncharted"}</sub></div>`).join("");
    }
    panel("Space agency",`<div id="office"><div class="officeTabs">${tabs.map((name,i)=>button("tab-"+i,name,i===tab)).join("")}</div>
      <div id="officeNote" role="status">${notice}</div>${content}</div>`,`${rank(save)} · ${p.credits} cr · ${p.science} RP`);
    const office=document.getElementById("office");
    let paint=p.paint;
    office.onclick=e=>{
      const b=e.target.closest("button");
      if(!b) return;
      if(b.dataset.paint!==undefined) {
        paint=+b.dataset.paint;
        office.querySelectorAll("[data-paint]").forEach(el=>el.classList.toggle("chosen",el===b));
        return;
      }
      const [what,num]=b.dataset.office.split("-"),i=+num;
      if(what==="tab") return show(i);
      if(what==="contract") return dispatch(i);
      if(what==="replay") {
        const record=p.log[i];
        panel(esc(record.name),`<canvas id="replay" width="600" height="225"></canvas><input type="range" aria-label="Replay position" id="scrub" value="0">
          <sub id="sample"></sub><p>Recorded progress, fuel (mint), heat (orange) and throttle (violet).</p>${button("back","Logbook")}`,esc(record.world));
        document.querySelector('[data-office=back]').onclick=()=>show(3);
        replay(record);
        return;
      }
      let note="";
      if(what==="apply"||what==="save") {
        const frame=+document.getElementById("frame").value;
        if(!p.owned.includes(frame)) {
          if(p.credits<frame*120) {document.getElementById("officeNote").textContent="Earn more credits on a mission.";return;}
          p.owned.push(frame);p.credits-=frame*120;
        }
        Object.assign(p,{paint,frame,flag:+document.getElementById("flag").value,
          name:document.getElementById("designName").value.trim()||"Pioneer"});
        if(what==="save") {p.designs.push(blueprint(save));note="Blueprint saved.";}
      }
      if(what==="tech" && research(p,i)) note=tech[i][0]+" researched.";
      if(what==="stock") {p.engine=null;note="Default settings restored with fitted mission hardware.";}
      if(what==="copy") p.designs.push({...structuredClone(p.designs[i]),name:p.designs[i].name.slice(0,18)+" copy"});
      if(what==="delete") {
        if(!b.dataset.confirm) {b.dataset.confirm="1";b.textContent="Confirm delete";return;}
        p.designs.splice(i,1);
      }
      if(what==="load") loadDesign(save,p.designs[i]);
      persist();build();
      if(what==="load"||what==="apply") notify("Design applied");
      else show(tab,note);
    };
  }
  return show;
}
