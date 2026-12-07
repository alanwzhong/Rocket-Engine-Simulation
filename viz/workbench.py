"""
Engine Explorer · Assembly workbench: a parts tray, an engine canvas with labelled slots, and an inspector.

The page is self-contained HTML hosted by the bridge component. Dragging, slot highlighting and the reasons
for a rejected drop are all handled in the browser (the reasons come from game.assembly, so Python and the
page agree). Only a completed placement or an explicit button (remove, undo, reset, apply) is sent back.

Placing a part works three ways:
  * drag a card onto a slot (mouse, pen or touch: pointer events);
  * click a card, then click a slot;
  * Tab to a card, Enter/Space to pick it, Tab to a slot, Enter/Space to place it (Esc cancels).
"""
from __future__ import annotations

import json

from game import assembly as asm
from viz.hostjs import FONT, HOST_JS, css_vars


def catalogue() -> dict:
    """Everything the page needs that never changes during a session (part list, slots, reasons)."""
    parts = {k: dict(name=p.name, icon=p.icon, slot=p.slot) for k, p in asm.PART_TYPES.items()}
    slots = {k: dict(name=s.name, accepts=s.accepts, where=s.where) for k, s in asm.SLOTS.items()}
    variants = {}
    for k, v in asm.VARIANTS.items():
        rows = [dict(key=key, label=asm.FULL_SETTINGS[key].label,
                     value=asm.FULL_SETTINGS[key].show(asm.FULL_SETTINGS[key].clamp(val)))
                for key, val in v.settings.items()]
        variants[k] = dict(part=v.part, name=v.name, effect=v.effect, rows=rows, settings=v.settings)
    reasons = {f"{v}|{s}": asm.check_drop(v, s)[1] for v in asm.VARIANTS for s in asm.SLOTS}
    return dict(parts=parts, slots=slots, variants=variants, reasons=reasons)


def workbench_html(light: bool = False, mission: bool = False) -> str:
    """The workbench page. mission=True: a Mission Mode build (no Apply; the mission's Attempt button runs it)."""
    cat = json.dumps(catalogue())
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL@20,400,0" rel="stylesheet">
<style>
{css_vars(light)}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; background: var(--bg); color: var(--ink); font-family: {FONT}; font-size: 14px; }}
.ms {{ font-family: 'Material Symbols Rounded'; font-size: 20px; line-height: 1; vertical-align: -4px; }}
#wb {{ display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 12px; padding: 10px; }}
.panel {{ background: var(--panel); border: 1.5px solid var(--line); border-radius: 12px; box-shadow: var(--shadow); }}
.ph {{ font-size: 11px; letter-spacing: .14em; text-transform: uppercase; color: var(--muted);
       padding: 10px 12px 6px; }}
#tray {{ grid-column: 1 / -1; padding-bottom: 6px; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
        column-gap: 4px; }}
#tray .ph {{ grid-column: 1 / -1; }}
.group {{ padding: 2px 8px 4px; }}
.card {{ display: grid; grid-template-columns: 80px minmax(0, 1fr); gap: 9px; align-items: center; width: 100%;
        text-align: left; margin: 0 0 6px; padding: 7px 9px; border-radius: 9px;
        border: 1.5px solid var(--line); background: var(--raised); color: var(--ink); font: inherit; cursor: grab;
        touch-action: pan-y; user-select: none; }}
/* a small drawing of the part, made by the same code that draws it on the engine canvas */
.thumb {{ width: 80px; height: 54px; border-radius: 6px; background: var(--bg); border: 1px solid var(--line);
         pointer-events: none; }}
.ghead {{ display: flex; width: 100%; gap: 7px; align-items: center; padding: 8px 9px; margin: 2px 0 6px;
         border-radius: 9px; border: 1.5px solid var(--line); background: var(--raised); color: var(--ink);
         font: inherit; cursor: pointer; text-align: left; }}
.ghead:hover {{ border-color: var(--accent); }}
.ghead:focus-visible {{ outline: 3px solid var(--accent); outline-offset: 2px; }}
.ghead[aria-expanded="true"] {{ border-color: var(--accent); background: var(--accent-soft); }}
.ghead .gt {{ flex: 1 1 auto; min-width: 0; }}
.ghead .gn {{ font-weight: 700; display: block; }}
.ghead .cur {{ display: block; font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden;
              text-overflow: ellipsis; }}
.ghead .cur.on {{ color: var(--ok); font-weight: 600; }}
.ghead .thumb {{ width: 54px; height: 36px; flex: 0 0 auto; }}
.ghead .chev {{ transition: transform .15s; }}
.ghead[aria-expanded="true"] .chev {{ transform: rotate(180deg); }}
/* touch drags start on the grip only, so a swipe on the rest of the card still scrolls the page */
.grip {{ float: right; margin: -2px -4px 0 6px; padding: 2px 6px; border-radius: 6px; color: var(--muted);
        font-size: 16px; line-height: 1; touch-action: none; cursor: grab; }}
.grip:hover {{ background: var(--accent-soft); color: var(--accent-ink); }}
.card:hover {{ border-color: var(--accent); }}
.card:focus-visible, .slot:focus-visible {{ outline: 3px solid var(--accent); outline-offset: 2px; }}
.card[aria-pressed="true"] {{ border-color: var(--accent); background: var(--accent-soft); }}
.card.fitted .txt::after {{ content: "fitted"; display: block; text-align: right; font-size: 11px;
                            color: var(--ok); font-weight: 700; }}
.card .n {{ font-weight: 600; }}
.card .e {{ color: var(--muted); font-size: 12px; margin-top: 2px; line-height: 1.3; display: -webkit-box;
           -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }}
#stage {{ position: relative; padding: 6px; }}
#canvas {{ width: 100%; height: auto; display: block; }}
.slot rect.zone {{ fill: transparent; stroke: var(--strong); stroke-width: 1.6; stroke-dasharray: 7 5; rx: 12; }}
.slot.filled rect.zone {{ stroke: var(--accent); stroke-dasharray: none; stroke-opacity: .55; }}
.slot {{ cursor: pointer; outline: none; }}
.slot .lbl {{ fill: var(--ink); font-size: 13px; font-weight: 600; }}
.slot .sub {{ fill: var(--muted); font-size: 11.5px; }}
.slot .pin {{ fill: var(--panel); stroke: var(--strong); stroke-width: 1.5; }}
.picking .slot.compat rect.zone, .dragging .slot.compat rect.zone {{ stroke: var(--ok); stroke-width: 2.6;
   stroke-dasharray: none; fill: var(--ok-soft); }}
.picking .slot.compat .pin, .dragging .slot.compat .pin {{ fill: var(--ok); stroke: var(--ok); }}
.picking .slot.incompat, .dragging .slot.incompat {{ opacity: .45; }}
.dragging .slot.over.compat rect.zone {{ stroke-width: 4; }}
.dragging .slot.over.incompat {{ opacity: 1; }}
.dragging .slot.over.incompat rect.zone {{ stroke: var(--bad); stroke-dasharray: none; fill: var(--bad-soft); }}
.slot.sel rect.zone {{ stroke: var(--accent); stroke-width: 3; stroke-dasharray: none; }}
.shake {{ animation: shake .35s; }}
@keyframes shake {{ 0%,100% {{ transform: translateX(0); }} 25% {{ transform: translateX(-6px); }}
                   75% {{ transform: translateX(6px); }} }}
#ghost {{ position: fixed; pointer-events: none; z-index: 10; padding: 7px 11px; border-radius: 9px;
         background: var(--accent); color: var(--accent-contrast); font-weight: 600;
         box-shadow: 0 6px 18px rgba(0,0,0,.25);
         display: none; transform: translate(-50%, -120%); white-space: nowrap; }}
#insp {{ padding-bottom: 10px; }}
#insp .body {{ padding: 0 12px; }}
#insp h3 {{ margin: 2px 0 4px; font-size: 17px; }}
.tag {{ display: inline-block; font-size: 11.5px; font-weight: 700; padding: 2px 9px; border-radius: 999px;
       background: var(--accent-soft); color: var(--accent-ink); }}
table {{ width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 13px; }}
th {{ text-align: left; color: var(--muted); font-weight: 600; font-size: 11.5px; padding: 4px 4px;
     border-bottom: 1px solid var(--line); }}
td {{ padding: 5px 4px; border-bottom: 1px solid var(--line); vertical-align: top; }}
td.new {{ font-weight: 700; color: var(--accent-ink); }}
.muted {{ color: var(--muted); }}
#bar {{ grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 10px 12px; }}
#msg {{ flex: 1 1 260px; min-height: 22px; font-weight: 600; }}
#msg.ok {{ color: var(--ok); }} #msg.bad {{ color: var(--bad); }}
.btn {{ font: 600 14px {FONT}; padding: 8px 14px; border-radius: 9px; border: 1.5px solid var(--strong);
       background: var(--raised); color: var(--ink); cursor: pointer; }}
.btn:hover:not(:disabled) {{ border-color: var(--accent); }}
.btn:disabled {{ opacity: .45; cursor: default; }}
.btn.primary {{ background: #0284c7; border-color: #0369a1; color: #fff; }}
.btn.primary:hover:not(:disabled) {{ background: #0369a1; }}
@media (max-width: 900px) {{
  #wb {{ grid-template-columns: 1fr; }}
  #tray {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@media (max-width: 520px) {{ #tray {{ grid-template-columns: 1fr; }} }}
</style></head><body>
<div id="wb">
  <div class="panel" id="tray" aria-label="Parts tray">
    <div class="ph">Parts tray · open a category, then drag a part (on touch: by the ⠿ grip), or tap / click
      then place</div></div>
  <div class="panel" id="stage"><div class="ph">Engine canvas · slots light up green where a part fits</div>
    <svg id="canvas" viewBox="0 0 760 420" role="group" aria-label="Engine with four slots"></svg></div>
  <div class="panel" id="insp" aria-live="polite"><div class="ph">Inspector</div><div class="body" id="ib"></div></div>
  <div class="panel" id="bar">
    <div id="msg" role="status" aria-live="polite">Pick a part from the tray.</div>
    <button class="btn" id="undo"><span class="ms">undo</span> Undo</button>
    <button class="btn" id="reset"><span class="ms">restart_alt</span> Reset</button>
    <button class="btn primary" id="apply"{' hidden' if mission else ''}><span class="ms">download_done</span>
      Apply to Full Engine Lab</button>
  </div>
</div>
<div id="ghost"></div>
<script>
{HOST_JS}
(function () {{
  const CAT = {cat}, MISSION = {json.dumps(mission)};
  let D = {{slots: {{}}, now: {{}}, can_undo: false, changes: [], message: null}};
  let picked = null, focusSlot = null, drag = null, suppressClick = false, openGroup = null;
  const svg = document.getElementById("canvas"), msg = document.getElementById("msg");
  const NS = "http://www.w3.org/2000/svg";

  // ---------------- geometry of the canvas (engine lies horizontally, flow left -> right)
  const SLOT_BOX = {{
    pump_bay:      [40, 46, 270, 78, [[275, 84], [175, 124]]],
    injector_head: [132, 150, 92, 150, [[178, 145], [228, 225]]],
    chamber_wall:  [234, 132, 232, 186, [[229, 225], [471, 225]]],
    nozzle_flange: [476, 100, 270, 250, [[471, 225]]],
  }};
  const CY = 225;

  function el(tag, attrs, parent) {{
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }}
  function eps(v) {{ return v && CAT.variants[v].settings.eps || 6; }}

  // ---------------- part drawings (simplified side views)
  function drawBase(g) {{
    // feed lines and the always-present chamber gas core, so empty slots still read as an engine
    el("path", {{d: "M175 122 L175 145", stroke: "var(--strong)", "stroke-width": 3, fill: "none"}}, g);
    el("rect", {{x: 244, y: 178, width: 200, height: 94, rx: 10, fill: "var(--neutral-soft)",
                stroke: "var(--strong)", "stroke-width": 1.2}}, g);
    el("path", {{d: "M444 178 Q462 205 471 211 L471 239 Q462 245 444 272 Z", fill: "var(--neutral-soft)",
                stroke: "var(--strong)", "stroke-width": 1.2}}, g);
    const t = el("text", {{x: 344, y: 230, "text-anchor": "middle", "font-size": 12, fill: "var(--muted)"}}, g);
    t.textContent = "combustion chamber";
  }}
  function drawPart(g, slot, v, thumb) {{
    const s = CAT.variants[v].settings;
    if (slot === "nozzle_flange") {{
      const re = Math.min(110, 16 * Math.sqrt(eps(v))), L = Math.min(250, 70 + re * 1.6);
      el("path", {{d: `M471 ${{CY - 15}} Q${{471 + L * .35}} ${{CY - 18}} ${{471 + L}} ${{CY - re}}
                    L${{471 + L}} ${{CY + re}}
                    Q${{471 + L * .35}} ${{CY + 18}} 471 ${{CY + 15}} Z`, fill: "url(#metal)",
                  stroke: "var(--metal-dark)", "stroke-width": 1.5}}, g);
      if (thumb) return;
      const t = el("text", {{x: 471 + L / 2, y: CY + 5, "text-anchor": "middle", "font-size": 12,
                            "font-weight": 700, fill: "var(--ink)"}}, g);
      t.textContent = "ε " + eps(v);
    }} else if (slot === "chamber_wall") {{
      if (s.cool === "none") {{
        el("rect", {{x: 240, y: 172, width: 210, height: 106, rx: 12, fill: "none", stroke: "#ea580c",
                    "stroke-width": 5, opacity: .9}}, g);
        return;
      }}
      const n = Math.round((s.nch || 100) / 10), deep = (s.hch || 2.5) > 3;
      for (const y of [166, 284]) {{
        el("rect", {{x: 238, y: y - (deep ? 9 : 6), width: 214, height: deep ? 18 : 12, rx: 5,
                    fill: "#1d4ed8", opacity: .22}}, g);
        for (let i = 0; i < n; i++) {{
          const x = 244 + i * (202 / Math.max(n - 1, 1));
          el("line", {{x1: x, x2: x, y1: y - (deep ? 8 : 5), y2: y + (deep ? 8 : 5), stroke: "#3b82f6",
                      "stroke-width": 1.6}}, g);
        }}
      }}
      if (s.film) el("rect", {{x: 248, y: 181, width: 192, height: 88, rx: 8, fill: "none", stroke: "#f59e0b",
                              "stroke-width": 2, "stroke-dasharray": "3 4"}}, g);
    }} else if (slot === "pump_bay") {{
      el("circle", {{cx: 120, cy: 64, r: 22, fill: "url(#metal)", stroke: "var(--metal-dark)"}}, g);
      el("circle", {{cx: 230, cy: 64, r: 22, fill: "url(#metal)", stroke: "var(--metal-dark)"}}, g);
      const lab = (x, txt, y = 104) => {{
        if (thumb) return;                                   // too small to read on a tray thumbnail
        const t = el("text", {{x: x, y: y, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)"}}, g);
        t.textContent = txt;
      }};
      lab(120, "fuel pump"); lab(230, "LOX pump");
      if (s.cyc === "none") {{ lab(175, "pressures", 49); lab(175, "imposed", 61); return; }}   // between the pumps
      el("line", {{x1: 142, x2: 208, y1: 64, y2: 64, stroke: "var(--metal-dark)", "stroke-width": 4}}, g);
      el("polygon", {{points: "160,48 192,52 192,76 160,80", fill: "#a78bfa", stroke: "#7c3aed"}}, g);
      lab(176, s.cyc === "expander" ? "turbine (hot fuel)" : "turbine", 118);   // below the pump labels
      if (s.cyc === "gas_generator") {{
        // gas generator to the right of the slot's label, feeding the turbine; its exhaust is dumped overboard
        el("path", {{d: "M268 35 L200 35 L186 49", stroke: "#f97316", "stroke-width": 2, fill: "none"}}, g);
        el("rect", {{x: 268, y: 26, width: 22, height: 18, rx: 3, fill: "#f97316"}}, g);
        el("path", {{d: "M290 35 L302 35 L302 22", stroke: "#f97316", "stroke-width": 2, fill: "none",
                    "stroke-dasharray": "4 3"}}, g);
      }} else {{
        el("path", {{d: "M300 150 C320 100 210 110 192 76", stroke: "#3b82f6", "stroke-width": 2.2, fill: "none",
                    "marker-end": "url(#arrow)"}}, g);
      }}
    }} else if (slot === "injector_head") {{
      const valve = (x, open, col) => {{
        for (const sgn of [-1, 1])
          el("polygon", {{points: `${{x + 14 * sgn}},${{CY - 52}} ${{x}},${{CY - 42}} ${{x + 14 * sgn}},${{CY - 32}}`,
                         fill: col}}, g);
        const t = el("text", {{x: x, y: CY - 58, "text-anchor": "middle", "font-size": 11, "font-weight": 700,
                              fill: "var(--ink)"}}, g); t.textContent = open + "%";
        // opening gauge under the valve: readable even on a small tray thumbnail
        el("rect", {{x: x - 15, y: CY - 27, width: 30, height: 6, rx: 3, fill: "var(--line)"}}, g);
        el("rect", {{x: x - 15, y: CY - 27, width: 30 * open / 100, height: 6, rx: 3, fill: col}}, g);
      }};
      valve(156, s.fv, "#f59e0b"); valve(198, s.ov, "#38bdf8");
      el("rect", {{x: 214, y: 172, width: 12, height: 106, rx: 3, fill: "url(#metal)",
                  stroke: "var(--metal-dark)"}}, g);
      const big = (s.injf || 55) > 60;
      for (let i = 0; i < 6; i++) el("circle", {{cx: 220, cy: 184 + i * 16.5, r: big ? 3.4 : 2.2,
                                                fill: "var(--panel)"}}, g);
    }}
  }}

  function drawCanvas() {{
    svg.innerHTML = `<defs>
      <linearGradient id="metal" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--metal)"/>
        <stop offset=".5" stop-color="var(--raised)"/><stop offset="1" stop-color="var(--metal-dark)"/></linearGradient>
      <marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto">
        <path d="M0,0 L8,4 L0,8 z" fill="#3b82f6"/></marker></defs>`;
    drawBase(el("g", {{}}, svg));
    for (const key in SLOT_BOX) {{
      const [x, y, w, h, pins] = SLOT_BOX[key], fitted = D.slots[key];
      const g = el("g", {{class: "slot" + (fitted ? " filled" : ""), "data-slot": key, tabindex: 0,
                         role: "button", "aria-label": CAT.slots[key].name + (fitted ? ": " +
                         CAT.variants[fitted].name : ": empty")}}, svg);
      el("rect", {{class: "zone", x: x, y: y, width: w, height: h}}, g);
      if (fitted) drawPart(g, key, fitted);
      for (const [px, py] of pins) el("rect", {{class: "pin", x: px - 5, y: py - 5, width: 10, height: 10}}, g);
      // labels sit outside their slot where they cannot collide: pump bay inside top-left, injector below-left,
      // chamber wall below-right, nozzle inside top-right
      const right = key === "nozzle_flange" || key === "chamber_wall";
      const lx = right ? x + w - 6 : x + 8, anchor = right ? "end" : "start";
      const ly = key === "pump_bay" ? y - 22 : key === "chamber_wall" || key === "injector_head" ? y + h + 18 : y + 18;
      const t1 = el("text", {{class: "lbl", x: lx, y: ly, "text-anchor": anchor}}, g);
      t1.textContent = CAT.slots[key].name;
      const t2 = el("text", {{class: "sub", x: lx, y: ly + 15, "text-anchor": anchor}}, g);
      t2.textContent = fitted ? CAT.variants[fitted].name : "empty · the lab setting stays";
    }}
    markSlots();
  }}

  // ---------------- tray and inspector
  // the part on its own, framed by its slot's region of the canvas (one scale for every variant of a part)
  const THUMB_BOX = {{nozzle_flange: [462, 108, 266, 234], chamber_wall: [230, 152, 228, 146],
                     pump_bay: [90, 14, 220, 80], injector_head: [136, 152, 96, 66]}};
  function thumb(vk) {{
    const slot = CAT.parts[CAT.variants[vk].part].slot, [x, y, w, h] = THUMB_BOX[slot];
    const s = el("svg", {{class: "thumb", viewBox: `${{x}} ${{y}} ${{w}} ${{h}}`, "aria-hidden": "true"}});
    if (slot === "chamber_wall")
      el("rect", {{x: 244, y: 178, width: 200, height: 94, rx: 10, fill: "var(--neutral-soft)",
                  stroke: "var(--strong)", "stroke-width": 1.2}}, s);
    drawPart(el("g", {{}}, s), slot, vk, true);
    return s;
  }}
  function toggleGroup(pk, open) {{
    openGroup = open === undefined ? (openGroup === pk ? null : pk) : (open ? pk : null);
    drawTray(); rlFitHeight();
  }}
  function drawTray() {{
    const tray = document.getElementById("tray");
    tray.querySelectorAll(".group").forEach(n => n.remove());
    const fitted = new Set(Object.values(D.slots));
    for (const pk in CAT.parts) {{
      const grp = document.createElement("div"); grp.className = "group"; grp.dataset.group = pk;
      const cur = D.slots[CAT.parts[pk].slot], open = openGroup === pk;
      const head = document.createElement("button");
      head.className = "ghead"; head.dataset.group = pk;
      head.setAttribute("aria-expanded", open ? "true" : "false");
      const now = cur ? "Fitted: " + CAT.variants[cur].name : "Nothing fitted";
      head.innerHTML = `<span class="ms">${{CAT.parts[pk].icon}}</span><span class="gt"><span class="gn">
        ${{CAT.parts[pk].name}}</span><span class="cur${{cur ? " on" : ""}}">${{now}}</span></span>
        <span class="ms chev">expand_more</span>`;
      if (cur) head.insertBefore(thumb(cur), head.querySelector(".chev"));
      grp.appendChild(head);
      if (open) {{
        for (const vk in CAT.variants) {{
          const v = CAT.variants[vk];
          if (v.part !== pk) continue;
          const b = document.createElement("button");
          b.className = "card" + (fitted.has(vk) ? " fitted" : ""); b.dataset.variant = vk;
          b.setAttribute("aria-pressed", picked === vk ? "true" : "false");
          b.innerHTML = `<div class="txt"><span class="grip" aria-hidden="true" title="Drag">⠿</span>
            <div class="n">${{v.name}}</div><div class="e">${{v.effect}}</div></div>`;
          b.insertBefore(thumb(vk), b.firstChild);
          grp.appendChild(b);
        }}
      }}
      tray.appendChild(grp);
    }}
  }}
  function inspect(vk, slot) {{
    const ib = document.getElementById("ib");
    if (!vk && MISSION) {{
      const n = Object.keys(D.slots).length;
      const rows = Object.keys(CAT.slots).map(s => `<tr><td>${{CAT.slots[s].name}}</td>
        <td class="${{D.slots[s] ? "new" : "muted"}}">${{D.slots[s] ? CAT.variants[D.slots[s]].name : "empty"}}</td>
        </tr>`);
      ib.innerHTML = `<h3>Your build</h3><div class="muted">${{n}} of 4 slots fitted. ${{n < 4 ? "Fill every slot, then"
        : "Ready:"}} press <b>Attempt mission</b> below the workbench.</div>
        <table><tr><th>Slot</th><th>Part</th></tr>${{rows.join("")}}</table>`;
      return;
    }}
    if (!vk) {{
      const rows = D.changes.map(r => `<tr><td>${{r[0]}}</td><td>${{r[1]}}</td>
        <td class="new">${{r[2]}}</td></tr>`).join("");
      ib.innerHTML = `<h3>Your assembly</h3><div class="muted">${{Object.keys(D.slots).length}} of 4 slots fitted.
        Empty slots keep the lab's current setting.</div>` + (rows ? `<table><tr><th>Lab control</th><th>Now</th>
        <th>After Apply</th></tr>${{rows}}</table>` : `<p class="muted">Nothing to change yet: fit a part that
        differs from the lab.</p>`);
      return;
    }}
    const v = CAT.variants[vk], fits = CAT.parts[v.part].slot;
    const rows = v.rows.map(r => `<tr><td>${{r.label}}</td><td>${{D.now[r.key] || "—"}}</td>
      <td class="new">${{r.value}}</td></tr>`).join("");
    ib.innerHTML = `<h3>${{v.name}}</h3><span class="tag">${{CAT.parts[v.part].name}}</span>
      <p>${{v.effect}}</p><div class="muted">Fits: <b>${{CAT.slots[fits].name}}</b></div>
      <table><tr><th>${{MISSION ? "Setting it fixes" : "Lab control it sets"}}</th>
        <th>${{MISSION ? "Engine now" : "Lab now"}}</th><th>This part</th></tr>${{rows}}</table>
      <div class="muted">${{MISSION ? "Everything else is fixed by the mission."
                                    : "Every other lab setting is left as it is."}}</div>` +
      (slot ? `<p><button class="btn" id="rm"><span class="ms">eject</span> Remove from slot</button></p>` : "");
    if (slot) document.getElementById("rm").onclick = () => rlSend({{type: "remove", slot: slot}});
  }}
  function say(text, ok) {{ msg.textContent = text; msg.className = ok === undefined ? "" : ok ? "ok" : "bad"; }}

  // ---------------- picking, dragging and placing
  function markSlots(over) {{
    svg.querySelectorAll(".slot").forEach(g => {{
      const key = g.dataset.slot, v = drag ? drag.v : picked;
      g.classList.toggle("compat", !!v && CAT.slots[key].accepts === CAT.variants[v].part);
      g.classList.toggle("incompat", !!v && CAT.slots[key].accepts !== CAT.variants[v].part);
      g.classList.toggle("over", over === key);
    }});
    document.body.classList.toggle("picking", !!picked && !drag);
    document.body.classList.toggle("dragging", !!drag);
  }}
  function pick(vk) {{
    picked = picked === vk ? null : vk;
    drawTray(); markSlots(); inspect(picked);
    if (picked) say(`Picked ${{CAT.variants[picked].name}}: click the green slot (or Tab to it and press Enter).`);
    else say("Pick a part from the tray.");
  }}
  function tryPlace(vk, slot) {{
    const reason = CAT.reasons[vk + "|" + slot], ok = CAT.slots[slot].accepts === CAT.variants[vk].part;
    if (!ok) {{
      say("Rejected: " + reason, false);
      const g = svg.querySelector(`[data-slot="${{slot}}"]`); g.classList.remove("shake"); void g.getBBox();
      g.classList.add("shake");
      return;
    }}
    say("Fitting " + CAT.variants[vk].name + "…", true);
    picked = null; markSlots(); toggleGroup(CAT.variants[vk].part, false);
    rlSend({{type: "place", variant: vk, slot: slot}});
  }}
  function slotAt(x, y) {{
    const hit = document.elementFromPoint(x, y);
    const g = hit && hit.closest ? hit.closest(".slot") : null;
    return g ? g.dataset.slot : null;
  }}
  const ghost = document.getElementById("ghost");
  function finishDrag(e, cancelled) {{
    const c = e.target && e.target.closest ? e.target.closest(".card") : null;
    if (c) c._start = null;
    if (!drag) return;
    const v = drag.v, slot = cancelled ? null : slotAt(e.clientX, e.clientY);
    drag = null; ghost.style.display = "none"; markSlots();
    if (!cancelled) {{
      // a click may follow on the card (if released over it); swallow only that one, never a later click
      suppressClick = true;
      setTimeout(() => {{ suppressClick = false; }}, 0);
      if (slot) tryPlace(v, slot); else say("Dropped outside the engine: nothing changed.");
    }}
  }}
  document.addEventListener("pointerdown", e => {{
    if (e.pointerType === "mouse" && e.button !== 0) return;
    const c = e.target.closest(".card"); if (!c) return;
    if (e.pointerType === "touch" && !e.target.closest(".grip")) return;   // a touch on the card body scrolls or taps
    drag = null; c._start = {{x: e.clientX, y: e.clientY, id: e.pointerId}};
    try {{ c.setPointerCapture(e.pointerId); }} catch (_) {{}}
  }});
  document.addEventListener("pointermove", e => {{
    const c = e.target.closest ? e.target.closest(".card") : null;
    if (!c || !c._start) return;
    if (!drag && Math.hypot(e.clientX - c._start.x, e.clientY - c._start.y) > 6) {{
      drag = {{v: c.dataset.variant}}; ghost.textContent = CAT.variants[drag.v].name; ghost.style.display = "block";
      inspect(drag.v);
    }}
    if (drag) {{
      ghost.style.left = e.clientX + "px"; ghost.style.top = e.clientY + "px";
      markSlots(slotAt(e.clientX, e.clientY));
    }}
  }});
  document.addEventListener("pointerup", e => finishDrag(e, false));
  document.addEventListener("pointercancel", e => finishDrag(e, true));
  document.addEventListener("click", e => {{
    if (suppressClick) {{ suppressClick = false; return; }}
    const h = e.target.closest(".ghead");
    if (h) {{ toggleGroup(h.dataset.group); return; }}
    const c = e.target.closest(".card");
    if (c) {{ pick(c.dataset.variant); return; }}
    const g = e.target.closest(".slot");
    if (g) activateSlot(g.dataset.slot);
  }});
  function activateSlot(slot) {{
    if (picked) {{ tryPlace(picked, slot); return; }}
    svg.querySelectorAll(".slot").forEach(n => n.classList.toggle("sel", n.dataset.slot === slot));
    if (D.slots[slot]) {{
      inspect(D.slots[slot], slot); say(CAT.slots[slot].name + ": " + CAT.variants[D.slots[slot]].name);
    }}
    else {{ inspect(null); toggleGroup(CAT.slots[slot].accepts, true);
           say(CAT.slots[slot].name + " is empty. Pick a " +
               CAT.parts[CAT.slots[slot].accepts].name.toLowerCase() + " from the tray (opened above)."); }}
  }}
  document.addEventListener("keydown", e => {{
    if (e.key === "Escape" && picked) {{ pick(picked); return; }}
    const g = e.target.closest && e.target.closest(".slot");
    if (g && (e.key === "Enter" || e.key === " ")) {{ e.preventDefault(); activateSlot(g.dataset.slot); }}
  }});
  document.getElementById("undo").onclick = () => rlSend({{type: "undo"}});
  document.getElementById("reset").onclick = () => rlSend({{type: "reset"}});
  document.getElementById("apply").onclick = () => rlSend({{type: "apply"}});

  // ---------------- data from Python (assembly state, lab values, last result) -- no page reload
  function render() {{
    drawTray(); drawCanvas(); inspect(picked);
    document.getElementById("undo").disabled = !D.can_undo;
    document.getElementById("reset").disabled = !Object.keys(D.slots).length;
    document.getElementById("apply").disabled = !D.changes.length;
    if (D.message) say(D.message.text, D.message.ok);
    rlFitHeight();
  }}
  rlOnData(d => {{ D = Object.assign(D, d); render(); }});
  window.workbenchState = () => D;            // used by the automated UI tests
  window.workbenchFlags = () => ({{picked: picked, dragging: !!drag, suppressClick: suppressClick}});
  render();
}})();
</script></body></html>"""
