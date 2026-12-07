"""
Shared pieces for pages hosted by the RocketLab bridge component (viz/bridge/index.html).

HOST_JS gives a page three functions:
  rlSend(event)      send an explicit action to Python (a completed placement, a button press);
  rlOnData(callback) receive small data updates from Python without reloading the page;
  rlFitHeight()      ask the bridge to size the frame to the page.
Outside the bridge (a plain components.html frame, or a browser tab) they are harmless no-ops.

THEME holds the colour tokens shared by the hosted pages, matching the app's dark and light themes.
"""
from __future__ import annotations

HOST_JS = """
function rlPost(msg) { try { if (window.parent !== window) window.parent.postMessage(msg, "*"); } catch (e) {} }
function rlSend(event) { rlPost({rocketlab: "event", event: event}); }
const rlDataHandlers = [];
function rlOnData(cb) { rlDataHandlers.push(cb); }
window.addEventListener("message", function (e) {
  const m = e.data || {};
  if (m.rocketlab === "data") rlDataHandlers.forEach(function (cb) { cb(m.data || {}); });
});
// Size the frame to the CONTENT (body), never to the document: the document is at least as tall as the frame,
// so measuring it after each resize would grow the frame a little every time, forever. Only real changes are
// reported, and only a change of width re-measures on resize (the height change we caused does not).
let rlLastH = 0, rlLastW = 0;
function rlFitHeight() {
  const h = Math.ceil(document.body.getBoundingClientRect().height) + 6;
  if (Math.abs(h - rlLastH) > 2) { rlLastH = h; rlPost({rocketlab: "height", height: h}); }
}
window.addEventListener("load", function () {
  rlLastW = window.innerWidth; rlPost({rocketlab: "ready"}); rlFitHeight();
});
window.addEventListener("resize", function () {
  if (window.innerWidth !== rlLastW) { rlLastW = window.innerWidth; rlFitHeight(); }
});
"""

THEME = {
    False: dict(bg="#0e1117", panel="#161b26", raised="#1e2533", line="#2c3546", strong="#475569", ink="#e2e8f0",
                muted="#94a3b8", accent="#38bdf8", accent_ink="#7dd3fc", accent_contrast="#082f49",
                accent_soft="rgba(56,189,248,.14)",
                ok="#34d399", ok_soft="rgba(52,211,153,.14)", warn="#fbbf24", warn_soft="rgba(251,191,36,.14)",
                bad="#f87171", bad_soft="rgba(248,113,113,.16)", neutral_soft="rgba(148,163,184,.12)",
                metal="#94a3b8", metal_dark="#475569", sky_top="#020617", sky_low="#1e3a5f",
                ground="#3f3a2e", shadow="none"),
    True: dict(bg="#eef2f6", panel="#ffffff", raised="#f7f9fc", line="#cbd5e1", strong="#8796aa", ink="#0f172a",
               muted="#475569", accent="#0284c7", accent_ink="#075985", accent_contrast="#ffffff",
               accent_soft="#e0f2fe",
               ok="#15803d", ok_soft="#dcfce7", warn="#b45309", warn_soft="#fef3c7",
               bad="#b91c1c", bad_soft="#fee2e2", neutral_soft="#eef2f7",
               metal="#64748b", metal_dark="#334155", sky_top="#0b1d3a", sky_low="#bfdbfe",
               ground="#a8a29e", shadow="0 1px 3px rgba(15,23,42,.10)"),
}

FONT = "Inter, 'Source Sans Pro', 'Segoe UI', 'Helvetica Neue', Arial, sans-serif"


def css_vars(light: bool) -> str:
    """The theme tokens as CSS custom properties on :root."""
    t = THEME[bool(light)]
    return ":root{" + "".join(f"--{k.replace('_', '-')}:{v};" for k, v in t.items()) + "}"
