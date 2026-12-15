import {worlds,canFly} from "./expedition.js";
import {itinerary,activities} from "./activities.js";
import {facts} from "./program.js";

// The map camera projects each existing 3D planet into its corresponding anchor.
const nodes=[[164,119],[337,241],[367,89],[101,82],[470,233],[168,176],[300,154],[229,236],
  [107,278],[44,188],[260,183],[427,60],[72,128]];
export function atlas({stage,header,save,sandbox,selected,select}) {
  stage("map",`${header("System atlas","map","Navigation")}
    <section id="systemAtlas">
      <div class="orbitalPlane">
        <svg id="atlas" viewBox="0 0 520 360" aria-hidden="true">
          ${[55,86,116,160,191,226].map(r=>`<ellipse cx="260" cy="183" rx="${r}" ry="${r*.69}" stroke="#75b9e049" fill="none"/>`).join("")}
          <g id="transfer"></g>
        </svg>
        ${worlds.map((w,i)=>`<button data-atlas="${i}" style="left:${nodes[i][0]/5.2}%;top:${nodes[i][1]/3.6}%">
            <i id="world${i}"></i><span>${w.name}</span></button>`).join("")}
      </div>
      <article><small id="routeName"></small><h2 id="routeTitle"></h2>
        <p id="routeFact"></p><sub>Projected transfer · schematic, distances compressed. Select a world to preview its route.</sub>
        <button id="atlasGo" class="primary wide"></button></article>
    </section>`);
  const el=id=>document.getElementById(id);
  const buttons=document.querySelectorAll("[data-atlas]");
  function preview(i) {
    const [x,y]=nodes[i];
    const leg=i===5?"M168 176 a25 21 0 1 0 .1 0":`M168 176 Q ${(168+x)/2+24} ${(176+y)/2-69} ${x} ${y}`;
    el("transfer").innerHTML=`<path d="${leg}" fill="none" stroke="#56f9db" stroke-width="2" stroke-dasharray="5 4"/>
      ${save.motion?`<circle r="4" fill="white"><animateMotion dur="3s" repeatCount="indefinite" path="${leg}"/></circle>`:""}`;
    buttons.forEach(b=>b.setAttribute("aria-pressed",+b.dataset.atlas===i));
    el("routeName").textContent=worlds[i].name;
    el("routeTitle").textContent=itinerary[i]?activities[itinerary[i]][0]:i===3?"Ring crossing":"Solar orbit";
    el("routeFact").textContent=facts[i];
    const open=canFly(save,i,sandbox);
    el("atlasGo").disabled=!open;
    el("atlasGo").textContent=open?"Select destination":i>10?"Find in agency contracts":"Locked";
    el("atlasGo").onclick=()=>select(i);
  }
  buttons.forEach(b=>b.onclick=()=>preview(+b.dataset.atlas));
  preview(selected);
}
