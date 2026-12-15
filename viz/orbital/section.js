export function cutaway(panel,settings,run) {
  const valves=(settings.oxygenValve+settings.fuelValve)/2;
  const channels=settings.cooling;
  panel("Engine cutaway",`<div id="cutaway">
    <svg viewBox="0 0 500 320" role="img" aria-label="Fuel and oxidizer flow to the chamber, through the throat and out of the bell">
      <defs>
        <linearGradient id="hot" x2="0" y2="1"><stop stop-color="#fff798"/><stop offset=".42" stop-color="#ff8325"/><stop offset="1" stop-color="#e64f1311"/></linearGradient>
        <linearGradient id="case"><stop stop-color="#607c97"/><stop offset=".5" stop-color="#c1d8e8"/><stop offset="1" stop-color="#47617d"/></linearGradient>
      </defs>
      <g fill="#ceecff" font-size="15" font-weight="600">
        <text x="29" y="25">Fuel</text><text x="385" y="25">Oxygen</text>
        <text x="340" y="98">Injector</text><text x="340" y="144">Chamber</text>
        <text x="340" y="193">Throat</text><text x="340" y="254">Exhaust bell</text>
        <text x="20" y="146">Cooling jacket</text>
        <text x="20" y="168" fill="#69ebcb">${channels?"Active":"Bypassed"}</text>
      </g>
      <path d="M160 92h180m-195 47h200m-80 50h70m-39 60h40" stroke="#7c9ab6" stroke-dasharray="4 4"/>
      <path d="M188 79H312V142Q311 161 272 185Q272 222 326 270H174Q228 222 228 185Q189 161 188 142Z" fill="url(#case)"/>
      <path d="M203 97H297V139Q295 158 262 182Q261 220 309 270H191Q239 220 238 182Q204 158 203 139Z" fill="#172635"/>
      <g id="burnStream">
        <path class="fireball" d="M205 102H295V139Q284 151 261 183Q259 225 303 303H197Q240 225 239 183Q217 152 205 139Z" fill="url(#hot)"/>
        <path class="stream" d="M245 111L250 292M260 111L250 240" stroke="#fff8b7" stroke-width="5" opacity=".8"/>
      </g>
      <path d="M185 81H315" stroke="#ffad52" stroke-width="15"/>
      <g class="stream" fill="none" stroke-width="6" stroke-linejoin="round" style="animation-duration:${50/valves}s">
        <path stroke="#52e7ff" d="M65 20H127V48H213V109"/>
        <path stroke="#cf9bff" d="M376 20H357V48H272V109"/>
        ${channels?'<path stroke="#6dffd1" d="M125 48H154V218H198L216 183L181 149V71H236V110"/>':""}
      </g>
      <g stroke="#6582a3" stroke-width="4" fill="#112c45">
        <circle cx="127" cy="48" r="14"/><circle cx="357" cy="48" r="14"/>
      </g>
      <path stroke="#fca649" stroke-width="4" d="M119 48h16m-8-8v16m222-8h16m-8-8v16"/>
    </svg>
    <div class="line"><button id="flowToggle">Pause flow</button><button id="coolToggle">Trace jacket</button></div>
    <p id="cutText">Fuel and oxygen mix at the injector. Expanding hot gas accelerates through the throat and bell. ${run?`Measured chamber temperature · ${run.values.chamber.toFixed(0)} K.`:"Run a test for measured temperatures."}</p>
    <sub>Schematic flow · colors identify streams. The animation illustrates your selected cooling mode.</sub></div>`,"Combustion lab");
  const diagram=document.getElementById("cutaway");
  let paused=false;
  diagram.querySelector("#flowToggle").onclick=e=>{
    paused=!paused;
    for(const el of diagram.querySelectorAll(".stream,.fireball")) el.style.animationPlayState=paused?"paused":"running";
    e.target.textContent=paused?"Resume flow":"Pause flow";
  };
  diagram.querySelector("#coolToggle").onclick=()=>{
    const trace=diagram.querySelector('[stroke="#6dffd1"]');
    if(trace) trace.setAttribute("stroke-width",trace.getAttribute("stroke-width")==="11"?"6":"11");
    diagram.querySelector("#cutText").textContent=channels?
      "The mint line carries fuel past the hot wall before injection. Heat flows into the coolant. Narrower channels can increase pressure loss.":
      "The jacket is bypassed. Enable regenerative cooling under Conditions, then compare peak wall temperatures.";
  };
}
