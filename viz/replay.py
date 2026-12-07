"""
Launch Replay: the run (or flight) played back as a vehicle on a timeline.

One playback clock (a frame index) drives the vehicle view, the altitude profile and its marker, the readouts
and the timeline, so they always show the same instant. Three modes:

* "ascent"  -- a Full or Basic Lab run with a climb. The altitude is the PRESCRIBED climb the student chose
               (core.atmosphere.altitude_at): it sets the outside pressure; it is not computed from the thrust.
* "stand"   -- a run without a flight profile: the engine fires on a test stand.
* "flight"  -- a Flight Mission (core.flight): altitude, downrange and the orbit come from the flight model.

The data dict is built in Python (replay_from_run / replay_from_flight) and the page is self-contained HTML,
hosted by the bridge component; playback never talks to Streamlit.
"""
from __future__ import annotations

import json

import numpy as np

from viz.hostjs import FONT, HOST_JS, css_vars

N_FRAMES = 180


def _frames(t, extra_times=(), n=N_FRAMES):
    """Frame indices spread over the samples (plus the samples nearest the event times)."""
    t = np.asarray(t, dtype=float)
    idx = set(np.linspace(0, t.size - 1, min(n, t.size)).astype(int).tolist())
    for te in extra_times:
        idx.add(int(np.clip(np.searchsorted(t, te), 0, t.size - 1)))
    return sorted(idx)


def _series(values, idx, scale=1.0, digits=1):
    out = []
    for k in idx:
        v = values[k] if values is not None else None
        out.append(None if v is None or not np.isfinite(v) else round(float(v) * scale, digits + 2))
    return out


def replay_from_run(res, status=None):
    """Replay data for a Basic or Full Lab result. `status`: {"title", "ok"} for a mission attempt, or None."""
    cfg = res.config
    climb = getattr(cfg, "climb", None)
    ev = [("Ignition", float(cfg.valve_open_time))]
    if getattr(cfg, "throttle_time", None) is not None:
        ev.append(("Throttle change", float(cfg.throttle_time)))
    ev.append(("Shutdown", float(cfg.valve_close_time)))
    idx = _frames(res.t, [e[1] for e in ev])
    alt = res.altitude if climb else np.zeros_like(res.t)
    readouts = [dict(key="thrust", title="Thrust", unit="kN", digits=2, v=_series(res.thrust, idx, 1e-3, 2)),
                dict(key="pa", title="Outside pressure", unit="bar", digits=3, v=_series(res.pa, idx, 1e-5, 3)),
                dict(key="isp", title="Isp", unit="s", digits=0,
                     v=[None if res.mdot_out[k] <= 1e-9 else round(float(res.isp[k]), 1) for k in idx])]
    if climb:
        readouts.insert(0, dict(key="alt", title="Altitude", unit="km", digits=2, v=_series(alt, idx, 1e-3, 2)))
    end = ev[-1]
    return dict(
        mode="ascent" if climb else "stand",
        label="Prescribed ascent" if climb else "Test stand",
        note=("Altitude follows the climb you chose (standard atmosphere): it sets the outside pressure on the "
              "nozzle. It is not a trajectory computed from the thrust." if climb else
              "This run has no flight profile, so the engine fires on a test stand at constant outside pressure."),
        t=[round(float(res.t[k]), 5) for k in idx],
        alt=_series(alt, idx, 1.0, 1), downrange=None,
        thrust=_series(res.thrust, idx, 1.0 / max(float(res.thrust.max()), 1e-9), 3),
        readouts=readouts,
        events=[dict(name=n, t=te) for n, te in ev],
        status=status, final=f"{end[0]} at t = {end[1]:.2f} s", orbit=None)


def replay_from_flight(fr, status=None):
    """Replay data for a core.flight.FlightResult (the same result the mission is scored on)."""
    t = np.asarray(fr.t)
    idx = _frames(t, [e[1] for e in fr.events], n=240)
    readouts = [dict(key="alt", title="Altitude", unit="km", digits=1, v=_series(fr.altitude, idx, 1e-3, 1)),
                dict(key="v", title="Speed", unit="km/s", digits=2, v=_series(fr.speed, idx, 1e-3, 2)),
                dict(key="thrust", title="Thrust", unit="kN", digits=0, v=_series(fr.thrust, idx, 1e-3, 0)),
                dict(key="mass", title="Vehicle mass", unit="t", digits=2, v=_series(fr.mass, idx, 1e-3, 2))]
    tmax = max(float(np.max(fr.thrust)), 1e-9)
    last = fr.events[-1] if fr.events else ("End", float(t[-1]))
    return dict(
        mode="flight", label="Flight model",
        note=fr.note,
        t=[round(float(t[k]), 3) for k in idx],
        alt=_series(fr.altitude, idx, 1.0, 0), downrange=_series(fr.downrange, idx, 1.0, 0),
        thrust=_series(fr.thrust, idx, 1.0 / tmax, 3),
        readouts=readouts,
        events=[dict(name=n, t=float(te)) for n, te in fr.events],
        status=status, final=f"{last[0]} at t = {_clock(last[1])}",
        orbit=dict(R=fr.R_earth / 1e3, x=[round(float(fr.x[k]) / 1e3, 1) for k in idx],
                   y=[round(float(fr.y[k]) / 1e3, 1) for k in idx],
                   target=(fr.target_radius / 1e3 if fr.target_radius else None)))


def _clock(t):
    t = float(t)
    if t < 600:
        return f"{t:.1f} s"
    h, rem = divmod(int(round(t)), 3600)
    return f"{h} h {rem // 60:02d} min" if h else f"{rem // 60} min {rem % 60:02d} s"


def replay_html(data: dict, light: bool = False) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8">
<style>
{css_vars(light)}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; background: var(--bg); color: var(--ink); font-family: {FONT}; font-size: 14px; }}
#rp {{ display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr); gap: 10px; padding: 8px; }}
.panel {{ background: var(--panel); border: 1.5px solid var(--line); border-radius: 12px; box-shadow: var(--shadow);
         overflow: hidden; }}
.ph {{ font-size: 11px; letter-spacing: .14em; text-transform: uppercase; color: var(--muted); padding: 8px 12px 4px;
      display: flex; justify-content: space-between; gap: 8px; }}
.mode {{ font-weight: 700; color: var(--accent-ink); letter-spacing: .06em; }}
svg {{ display: block; width: 100%; height: auto; }}
#reads {{ grid-column: 1 / -1; display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; }}
.rd {{ background: var(--panel); border: 1.5px solid var(--line); border-radius: 10px; padding: 6px 10px; }}
.rd .k {{ font-size: 12px; color: var(--muted); font-weight: 600; }}
.rd .v {{ font: 700 22px ui-monospace, SFMono-Regular, Menlo, monospace; }}
.rd .v small {{ font: 600 12px {FONT}; color: var(--muted); margin-left: 3px; }}
#bar {{ grid-column: 1 / -1; padding: 8px 12px; }}
#slider {{ width: 100%; accent-color: var(--accent); }}
#ticks {{ position: relative; height: 18px; font-size: 11px; color: var(--muted); }}
#ticks span {{ position: absolute; transform: translateX(-50%); white-space: nowrap; }}
#ticks span::before {{ content: ""; position: absolute; left: 50%; top: -6px; height: 6px;
                      border-left: 2px solid var(--accent); }}
.row {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 4px; }}
.btn {{ font: 600 14px {FONT}; padding: 7px 13px; border-radius: 9px; border: 1.5px solid var(--strong);
       background: var(--raised); color: var(--ink); cursor: pointer; }}
.btn:hover {{ border-color: var(--accent); }}
.btn.primary {{ background: #0284c7; border-color: #0369a1; color: #fff; }}
.btn.ev {{ border-style: dashed; }}
#clock {{ font: 700 18px ui-monospace, SFMono-Regular, Menlo, monospace; margin-left: auto; }}
#note {{ grid-column: 1 / -1; font-size: 12.5px; color: var(--muted); padding: 0 4px; }}
#banner {{ position: absolute; left: 12px; right: 12px; bottom: 12px; padding: 8px 12px; border-radius: 10px;
          font-weight: 700; display: none; }}
#banner.ok {{ background: var(--ok-soft); color: var(--ok); border: 1.5px solid var(--ok); }}
#banner.bad {{ background: var(--bad-soft); color: var(--bad); border: 1.5px solid var(--bad); }}
#banner.neutral {{ background: var(--neutral-soft); color: var(--ink); border: 1.5px solid var(--strong); }}
#vehWrap {{ position: relative; }}
@media (max-width: 760px) {{ #rp {{ grid-template-columns: 1fr; }} }}
</style></head><body>
<div id="rp">
  <div class="panel"><div class="ph"><span>Vehicle</span><span class="mode" id="mode"></span></div>
    <div id="vehWrap"><svg id="veh" viewBox="0 0 400 360" aria-label="Vehicle view"></svg>
      <div id="banner" role="status" aria-live="polite"></div></div></div>
  <div class="panel"><div class="ph"><span id="ptitle">Altitude profile</span><span id="pmax"></span></div>
    <svg id="prof" viewBox="0 0 400 360" aria-label="Profile"></svg></div>
  <div id="reads"></div>
  <div class="panel" id="bar">
    <input id="slider" type="range" min="0" value="0" step="1" aria-label="Replay time">
    <div id="ticks"></div>
    <div class="row">
      <button class="btn primary" id="play">&#9654;&nbsp; Play</button>
      <button class="btn" id="pause">&#10074;&#10074;&nbsp; Pause</button>
      <button class="btn" id="restart">&#8634;&nbsp; Restart</button>
      <button class="btn" id="back">&#9664;&#9664;</button><button class="btn" id="fwd">&#9654;&#9654;</button>
      <span id="evb" class="row"></span>
      <span id="clock"></span>
    </div>
  </div>
  <div id="note"></div>
</div>
<script>
{HOST_JS}
(function () {{
  const R = {json.dumps(data)};
  const N = R.t.length, NS = "http://www.w3.org/2000/svg";
  let i = 0, playing = false, timer = null, run = 0;
  const slider = document.getElementById("slider"); slider.max = N - 1;
  document.getElementById("mode").textContent = R.label;
  document.getElementById("note").textContent = R.note;
  const alts = R.alt.map(a => a || 0), aMax = Math.max(1, ...alts);
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  function fmtT(t) {{
    if (t < 600) return "t = " + t.toFixed(t < 10 ? 3 : 1) + " s";
    const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60);
    return "t = " + (h ? h + " h " + String(m).padStart(2, "0") + " min" : m + " min " + Math.round(t % 60) + " s");
  }}
  function mixRgb(a, b, f) {{
    const p = s => [1, 3, 5].map(j => parseInt(s.slice(j, j + 2), 16));
    const x = p(a), y = p(b); return x.map((v, j) => Math.round(v + (y[j] - v) * f));
  }}
  // ---------------- readouts
  const reads = document.getElementById("reads");
  R.readouts.forEach(r => {{ const d = document.createElement("div"); d.className = "rd";
    d.innerHTML = `<div class="k">${{r.title}}</div><div class="v"><span></span><small>${{r.unit}}</small></div>`;
    reads.appendChild(d); }});
  // ---------------- timeline events (match nearest frame so rounded timestamps never skip the event frame)
  const evFrame = R.events.map(e => {{
    let best = 0, bestD = Infinity;
    for (let j = 0; j < N; j++) {{
      const d = Math.abs(R.t[j] - e.t);
      if (d < bestD) {{ bestD = d; best = j; }}
    }}
    return best;
  }});
  let lastLabel = -1e9;
  R.events.forEach((e, n) => {{
    const pos = 100 * evFrame[n] / Math.max(N - 1, 1);
    const s = document.createElement("span"); s.style.left = pos + "%"; s.title = e.name;
    if (pos > 85) s.style.transform = "translateX(-100%)";              // keep the last label inside the bar
    // label a tick only when there is room; crowded ones stay ticks (their buttons below still jump there)
    if (pos - lastLabel >= 14) {{ s.textContent = e.name.split(":")[0].split(" (")[0]; lastLabel = pos; }}
    else s.textContent = "\u200b";
    document.getElementById("ticks").appendChild(s);
    const b = document.createElement("button"); b.className = "btn ev"; b.textContent = "⤳ " + e.name;
    b.onclick = () => {{ stop(); show(evFrame[n]); }}; document.getElementById("evb").appendChild(b);
  }});
  // ---------------- vehicle view: sky by altitude, ground, layers reached, vehicle and plume
  const veh = document.getElementById("veh");
  const LAYERS = [[11e3, "Troposphere ends (11 km)"], [50e3, "Stratosphere ends (50 km)"],
                  [85e3, "Mesosphere ends (85 km)"], [100e3, "Edge of space (100 km)"]];
  function vehicle(alt, thr, n) {{
    const space = Math.max(0, Math.min(1, alt / 100e3));
    const skyRgb = mixRgb(css("--sky-low"), css("--sky-top"), Math.pow(space, .6));
    const sky = "rgb(" + skyRgb.join(",") + ")";
    const luma = 0.299 * skyRgb[0] + 0.587 * skyRgb[1] + 0.114 * skyRgb[2];
    const skyText = luma > 155 ? "#0f172a" : "#e2e8f0";
    const skyLine = luma > 155 ? "#475569" : "#94a3b8";
    // vertical scale: a window of +-span around the vehicle; ground and layer lines scroll past
    const span = R.mode === "stand" ? 1 : Math.max(2e3, Math.min(aMax * 0.6, 40e3)), cy = 190;
    const Y = h => cy - (h - alt) / span * 150;
    let s = `<rect x="0" y="0" width="400" height="360" fill="${{sky}}"/>`;
    if (R.mode !== "stand") {{
      LAYERS.forEach(([h, lab]) => {{ if (aMax >= h && Math.abs(Y(h) - cy) < 200)
        s += `<line x1="0" x2="400" y1="${{Y(h)}}" y2="${{Y(h)}}" stroke="${{skyLine}}" stroke-dasharray="6 6"/>
              <text x="8" y="${{Y(h) - 4}}" font-size="11" fill="${{skyText}}">${{lab}}</text>`; }});
      if (space > 0.5) for (let k = 0; k < 24; k++)
        s += `<circle cx="${{(k * 97) % 400}}" cy="${{(k * 53) % 300}}" r="1.1" fill="#fff"
               opacity="${{space - .4}}"/>`;
      const g = Y(0);
      if (g < 360) s += `<rect x="0" y="${{g}}" width="400" height="${{360 - g}}" fill="${{css("--ground")}}"/>
                         <rect x="170" y="${{g - 6}}" width="60" height="6" fill="#64748b"/>`;
      // altitude ladder
      for (let k = -4; k <= 4; k++) {{ const h = Math.round((alt + k * span / 3) / (span / 3)) * (span / 3);
        if (h < 0) continue; const y = Y(h); if (y < 0 || y > 360) continue;
        s += `<line x1="372" x2="392" y1="${{y}}" y2="${{y}}" stroke="${{skyLine}}"/>
              <text x="368" y="${{y + 4}}" font-size="10" text-anchor="end"
                fill="${{skyText}}">${{(h / 1e3).toFixed(h < 1e4 ? 1 : 0)}} km</text>`; }}
    }} else {{
      s += `<rect x="0" y="300" width="400" height="60" fill="${{css("--ground")}}"/>
            <rect x="140" y="70" width="12" height="230" fill="#64748b"/>
            <rect x="248" y="70" width="12" height="230" fill="#64748b"/>
            <rect x="140" y="70" width="120" height="10" fill="#64748b"/>`;
    }}
    // the vehicle (an original, simple illustration): body, nose, fins, nozzle and a plume sized by thrust
    const vy = R.mode === "stand" ? 90 : cy - 70, pl = 20 + 110 * (thr || 0);
    if (thr > 0.01) s += `<path d="M188 ${{vy + 150}} Q200 ${{vy + 150 + pl}} 212 ${{vy + 150}} Z" fill="#fb923c"
                            opacity=".9"/>
                          <path d="M193 ${{vy + 150}} Q200 ${{vy + 150 + pl * .6}} 207 ${{vy + 150}} Z"
                            fill="#fde68a"/>`;
    s += `<path d="M186 ${{vy + 30}} Q200 ${{vy - 18}} 214 ${{vy + 30}} Z" fill="#e2e8f0" stroke="#334155"/>
          <rect x="186" y="${{vy + 30}}" width="28" height="104" fill="#f1f5f9" stroke="#334155"/>
          <rect x="186" y="${{vy + 64}}" width="28" height="6" fill="#0284c7"/>
          <path d="M186 ${{vy + 108}} L172 ${{vy + 140}} L186 ${{vy + 134}} Z
                   M214 ${{vy + 108}} L228 ${{vy + 140}} L214 ${{vy + 134}} Z" fill="#0284c7"/>
          <path d="M192 ${{vy + 134}} L208 ${{vy + 134}} L212 ${{vy + 150}} L188 ${{vy + 150}} Z" fill="#475569"/>`;
    veh.innerHTML = s;
  }}
  // ---------------- profile: altitude vs time (or the orbit for a flight), with the full path and a marker
  const prof = document.getElementById("prof");
  function profile(n) {{
    let s = "";
    if (R.orbit) {{
      document.getElementById("ptitle").textContent = "Orbit view (seen from above the orbit)";
      // low orbits hug the Earth at true scale: exaggerate altitude (radius = R + k * altitude) and say so
      const R0 = R.orbit.R, hMax = Math.max(1, ...R.orbit.x.map((x, j) => Math.hypot(x, R.orbit.y[j]) - R0));
      const kx = Math.max(1, Math.min(20, Math.floor(0.45 * R0 / hMax)));
      const sq = (x, y) => {{ const r = Math.hypot(x, y), a = Math.atan2(y, x), rr = R0 + (r - R0) * kx;
                              return [rr * Math.cos(a), rr * Math.sin(a)]; }};
      const pts = R.orbit.x.map((x, j) => sq(x, R.orbit.y[j]));
      const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
      const ext = Math.max(R0 * 1.15, ...xs.map(Math.abs), ...ys.map(Math.abs));
      const S = 165 / ext, X = x => 200 + x * S, Y = y => 180 - y * S;
      s += `<rect width="400" height="360" fill="${{css("--sky-top")}}"/>
            <circle cx="200" cy="180" r="${{R.orbit.R * S}}" fill="#1d4ed8" stroke="#93c5fd"/>
            <circle cx="200" cy="180" r="${{R.orbit.R * S * 1.016}}" fill="none" stroke="#93c5fd" opacity=".5"/>`;
      if (R.orbit.target) s += `<circle cx="200" cy="180" r="${{(R0 + (R.orbit.target - R0) * kx) * S}}" fill="none"
                                 stroke="#34d399" stroke-dasharray="5 5"/>`;
      if (kx > 1) s += `<text x="392" y="20" font-size="11" text-anchor="end" fill="#e2e8f0">altitude shown ×${{kx}}
                        </text>`;
      s += `<polyline points="${{xs.map((x, j) => X(x) + "," + Y(ys[j])).join(" ")}}" fill="none" stroke="#94a3b8"
             stroke-opacity=".55" stroke-width="1.5"/>`;
      s += `<polyline points="${{xs.slice(0, n + 1).map((x, j) => X(x) + "," + Y(ys[j])).join(" ")}}" fill="none"
             stroke="#fbbf24" stroke-width="2.2"/>`;
      s += `<circle cx="${{X(xs[n])}}" cy="${{Y(ys[n])}}" r="5" fill="#f97316" stroke="#fff"/>`;
      if (R.orbit.target) s += `<text x="8" y="352" font-size="11" fill="#34d399">dashed green: target orbit</text>`;
    }} else {{
      const tMax = R.t[N - 1] || 1, X = t => 46 + 340 * t / tMax, top = R.mode === "stand" ? 1 : aMax;
      const Y = a => 320 - 290 * (a / top);
      s += `<line x1="46" x2="386" y1="320" y2="320" stroke="var(--strong)"/>
            <line x1="46" x2="46" y1="30" y2="320" stroke="var(--strong)"/>
            <text x="216" y="350" font-size="11" text-anchor="middle" fill="var(--muted)">time (s)</text>`;
      if (R.mode === "stand") {{
        document.getElementById("ptitle").textContent = "Thrust over the run (no flight profile)";
        const th = R.thrust.map(v => v || 0), Yt = v => 320 - 280 * v;
        s += `<polyline points="${{R.t.map((t, j) => X(t) + "," + Yt(th[j])).join(" ")}}" fill="none"
               stroke="var(--strong)"/>`;
        s += `<polyline points="${{R.t.slice(0, n + 1).map((t, j) => X(t) + "," + Yt(th[j])).join(" ")}}" fill="none"
               stroke="var(--accent)" stroke-width="2.4"/>
               <circle cx="${{X(R.t[n])}}" cy="${{Yt(th[n])}}" r="5" fill="#f97316"/>`;
      }} else {{
        document.getElementById("ptitle").textContent = "Altitude profile (" + R.label.toLowerCase() + ")";
        s += `<text x="40" y="34" font-size="11" text-anchor="end"
                fill="var(--muted)">${{(top / 1e3).toFixed(0)}} km</text>
              <text x="40" y="320" font-size="11" text-anchor="end" fill="var(--muted)">0</text>`;
        s += `<polyline points="${{R.t.map((t, j) => X(t) + "," + Y(alts[j])).join(" ")}}" fill="none"
               stroke="var(--strong)"
               stroke-dasharray="4 4"/>`;
        s += `<polyline points="${{R.t.slice(0, n + 1).map((t, j) => X(t) + "," + Y(alts[j])).join(" ")}}" fill="none"
               stroke="var(--accent)" stroke-width="2.4"/>
               <circle cx="${{X(R.t[n])}}" cy="${{Y(alts[n])}}" r="5" fill="#f97316"/>`;
      }}
      R.events.forEach((e, k) => {{ const x = X(R.t[evFrame[k]]);
        s += `<line x1="${{x}}" x2="${{x}}" y1="30" y2="320" stroke="var(--accent)" stroke-dasharray="2 4"
               opacity=".6"/>`; }});
    }}
    prof.innerHTML = s;
  }}
  document.getElementById("pmax").textContent = R.mode === "stand" ? "" : "max " + (aMax / 1e3).toFixed(1) + " km";
  // ---------------- one clock for everything
  function show(j) {{
    i = Math.max(0, Math.min(N - 1, j)); slider.value = i;
    vehicle(alts[i], R.thrust[i], i); profile(i);
    reads.querySelectorAll(".rd").forEach((d, k) => {{ const v = R.readouts[k].v[i];
      d.querySelector("span").textContent =
        v === null || v === undefined ? "Unavailable" : v.toFixed(R.readouts[k].digits); }});
    document.getElementById("clock").textContent = fmtT(R.t[i]);
    const ban = document.getElementById("banner");
    if (i === N - 1) {{
      ban.style.display = "block";
      ban.className = R.status ? (R.status.ok ? "ok" : "bad") : "neutral";
      ban.textContent = (R.status ? R.status.title + " · " : "") + R.final;
    }} else ban.style.display = "none";
  }}
  function stop() {{ playing = false; run++; clearTimeout(timer); }}
  function play(fromStart) {{
    stop(); playing = true; const r = run;
    if (fromStart || i >= N - 1) show(0);
    (function tick() {{ if (!playing || r !== run) return;
      if (i >= N - 1) {{ stop(); return; }} show(i + 1); timer = setTimeout(tick, 45); }})();
  }}
  document.getElementById("play").onclick = () => play(false);
  document.getElementById("pause").onclick = stop;
  document.getElementById("restart").onclick = () => play(true);
  document.getElementById("back").onclick = () => {{ stop(); show(i - 1); }};
  document.getElementById("fwd").onclick = () => {{ stop(); show(i + 1); }};
  slider.oninput = e => {{ stop(); show(+e.target.value); }};
  window.replayIndex = () => i; window.replayTime = () => R.t[i];
  window.replayState = () => ({{i: i, n: N, t: R.t[i], alt: R.alt[i], mode: R.mode, label: R.label}});
  window.replayRead = (key) => {{ const k = R.readouts.findIndex(r => r.key === key);
    return k < 0 ? null : reads.querySelectorAll(".rd")[k].querySelector("span").textContent; }};
  window.replayBanner = () => document.getElementById("banner").style.display === "block" ?
    document.getElementById("banner").textContent : "";
  show(0);
}})();
</script></body></html>"""
