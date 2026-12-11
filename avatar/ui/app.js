// Polls the bridge's /status every 5 s and this PC's load every 2 s; no answer = OFFLINE.
// p11: when signed in (firebase.json + the owner's Google account), it listens to every bridge's machines record
// instead, so it works with no bridge on this machine (the owner's Mac); this PC's own bridge row still goes OFFLINE
// from /status at once.
const T = window.__TAURI__;
const invoke = T.core.invoke;
const win = T.window.getCurrentWindow();
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let last = null, lastAt = null, failedSince = null;
// p8 fix 4: the page only touches what changed; the last HTML written to the rows and the step bar
let rowsHtml = null, barHtml = null;
const setText = (el, t) => { if (el.textContent !== t) el.textContent = t; };

function row(k, cls, v) { return `<div class="row"><span class="k">${esc(k)}</span><span class="${cls}">${v}</span></div>`; }
function hhmmss(d) { return d.toTimeString().slice(0, 8); }

function render(s, offline) {
  const off = offline || !!(s && s.anyOffline);   // p11: with all bridges merged, any followed bridge offline
  const kind = off ? "off" : s && s.status === "in progress" ? "going" : "done";
  const wc = "wrap " + kind; if ($("wrap").className !== wc) $("wrap").className = wc;
  // the badge's status: offline > needs you (inbox has questions) > in progress > done (the owner's pick: "Yes, NEEDS YOU")
  const face = off ? "offline" : s.inbox > 0 ? "needs_you" : kind === "going" ? "in_progress" : "done";
  const bc = "badge " + { offline: "off", needs_you: "needs", in_progress: "going", done: "done" }[face];
  if ($("badge").className !== bc) $("badge").className = bc;
  $("badge").title = { offline: "Bridge offline", needs_you: `${s && s.inbox} question(s) wait for you`, in_progress: "In progress", done: "Done" }[face];
  showFace(face);
  const ib = $("binbox"), n = offline ? 0 : s.inbox;
  if (ib.hidden !== !n) ib.hidden = !n;
  setText(ib, String(n || ""));
  const b4n = $("b4n");   // s4: button 4 carries the same count as the badge
  if (b4n.hidden !== !n) b4n.hidden = !n;
  setText(b4n, String(n || ""));
  setText($("state"), offline || (s.anyOffline && !s.bridges.some((b) => b.online)) ? "OFFLINE"
    : (s.status === "in progress" ? "IN PROGRESS" : "DONE") + (s.anyOffline ? " · 1+ OFFLINE" : ""));
  setText($("clock"), offline ? (lastAt ? "last " + hhmmss(lastAt) : "") : hhmmss(new Date()));
  let bar;
  let h = "";
  if (offline) {
    const mins = Math.max(0, Math.round((Date.now() - failedSince) / 60000));
    h += row("bridge PC", "bad", `✕ no answer ${mins}m`);
    for (const k of ["linux box", "sessions", "inbox", "plan", "steps"]) h += row(k, "k", "—");
    bar = "<i></i>".repeat(4);
  } else {
    for (const b of s.bridges) {
      const name = s.merged ? "bridge " + b.name + (b.self ? " (here)" : "") : b.self ? "bridge PC" : "bridge " + b.name;
      const st = b.state && b.state.status;
      h += row(name, b.online ? (st === "in progress" ? "ok" : "v") : "bad",
        b.online ? `● ${st || "online"}` : `✕ ${b.seenAgoS == null ? "none" : "seen " + Math.round(b.seenAgoS / 60) + "m ago"}`);
    }
    if (authError) h += row("sign-in", "bad", esc(authError));
    if (packMsg) h += row("avatar pack", packMsg.startsWith("✕") ? "bad" : "ok", esc(packMsg));
    if (keyErr) h += row("hotkey", "bad", esc(keyErr));   // s5: the saved key was taken at start
    for (const x of s.hosts || []) {
      const both = x.ssh && x.ollama;
      const txt = x.ssh || x.ollama ? `${x.ssh ? "●" : "✕"} ssh ${x.ollama ? "●" : "✕"} ollama` : "✕ no link";
      h += row(x.name + " box", both ? "ok" : x.ssh ? "o" : "bad", txt);
    }
    h += row("sessions", "y", `${s.sessions} open · ${s.runs} run${s.runs === 1 ? "" : "s"}`);
    h += row("inbox", s.inbox ? "o" : "v", `${s.inbox} waiting${s.inbox ? " ▲" : ""}`);
    const p = s.plan;
    h += row("plan", "p", p ? `${esc(p.title)} · ${esc(p.phase)}` : "—");
    h += row("steps", "v", p ? `${p.stepsDone} / ${p.stepsAll}` : "—");
    bar = p && p.steps.length
      ? p.steps.map((x) => `<i class="${x.state === "done" ? "on" : x.state === "now" ? "now" : ""}" title="${esc(x.id)}: ${esc(x.state)}"></i>`).join("")
      : "<i></i>".repeat(4);
  }
  let changed = false;
  if (h !== rowsHtml) { $("rows").innerHTML = rowsHtml = h; changed = true; }
  if (bar !== barHtml) { $("bar").innerHTML = barHtml = bar; changed = true; }
  if (changed && shown === "box") fit();   // only a change of the rows can change the box's size
}

// Layers (plan b73e97ad p6; the owner's words, 2026-11-11: "I want this table is second layer, the first layer is a small
// avatar (later) now is a small bridge status, when click the menu appear ... the first button is the current table
// box"; "drop from top to bottom and circle on the right around the main node"). The badge stays still on screen; the
// window grows and moves around it so every layer fits.
const R = 92, ANG = [-78, -28, 22, 72, 122, 172, 222], GLOW = 14;   // s10: CONFIG at 122 (the owner's pick "A: 5th node below"); MENU at 172; ALARM at 222
const BOX_X = Math.max(...ANG.slice(0, 4).map((a) => R * Math.cos(a * Math.PI / 180))) + 26 + 18;  // right of every button (CONFIG sits left)
let layer = "closed";      // closed | menu | box | rates (p15) | send (plan c5cb9485 s1) | need (s4) | key | config | more (the MENU box) | alarm
let shown = "closed";      // the layer the window is sized for (it stays big while buttons fly back)
let badgeAt = null;        // the badge centre in window CSS px (unzoomed), from the last layout
let badgePx = null;        // the same in device px (zoom and Windows text size applied)
const btns = [...document.querySelectorAll(".btn")];

function rects(state) {
  // every visible part, in CSS px around the badge centre (0, 0)
  const r = [[-38, -38, 38, 38]];
  if (state === "closed") return r;
  const b1 = [R * Math.cos(ANG[0] * Math.PI / 180), R * Math.sin(ANG[0] * Math.PI / 180)];
  ANG.forEach((a) => { const x = R * Math.cos(a * Math.PI / 180), y = R * Math.sin(a * Math.PI / 180); r.push([x - 26, y - 26, x + 26, y + 26]); });
  const b2 = [R * Math.cos(ANG[1] * Math.PI / 180), R * Math.sin(ANG[1] * Math.PI / 180)];
  if (state === "menu") {
    r.push([b1[0] + 30, b1[1] - 14, b1[0] + 130, b1[1] + 14]);  // the STATUS label on hover
    r.push([b2[0] + 30, b2[1] - 14, b2[0] + 120, b2[1] + 14]);  // the RATES label on hover (p15)
    const b3 = [R * Math.cos(ANG[2] * Math.PI / 180), R * Math.sin(ANG[2] * Math.PI / 180)];
    r.push([b3[0] + 30, b3[1] - 14, b3[0] + 120, b3[1] + 14]);  // the SEND label on hover (s1)
    const b4 = [R * Math.cos(ANG[3] * Math.PI / 180), R * Math.sin(ANG[3] * Math.PI / 180)];
    r.push([b4[0] + 30, b4[1] - 14, b4[0] + 150, b4[1] + 14]);  // the NEEDS YOU label on hover (s4)
  }
  if (state === "box" || state === "rates" || state === "send" || state === "need" || state === "key" || state === "config" || state === "more" || state === "alarm") {
    const w = $({ box: "wrap", rates: "rwrap", send: "swrap", need: "nwrap", key: "kwrap", config: "cwrap", more: "mwrap", alarm: "awrap" }[state]).getBoundingClientRect(), z = zoom || 1;
    const x0 = BOX_X, y0 = b1[1] - 26 - 14;
    r.push([x0, y0, x0 + w.width / z, y0 + w.height / z]);
  }
  return r;
}

// one fit at a time: a notice can arrive while a layer opens, and each fit moves the window from where the last left it
let fitLine = Promise.resolve();
function fit() { return (fitLine = fitLine.then(fitNow, fitNow)); }
async function fitNow() {
  const state = shown, rs = rects(state);
  const nt = await noticeRect(state, rs);
  if (nt) rs.push(nt);
  const minx = Math.min(...rs.map((r) => r[0])) - GLOW, miny = Math.min(...rs.map((r) => r[1])) - GLOW;
  const maxx = Math.max(...rs.map((r) => r[2])) + GLOW, maxy = Math.max(...rs.map((r) => r[3])) + GLOW;
  const cx = -minx, cy = -miny;  // the badge centre in the window
  const place = (el, x, y) => { el.style.left = `${x}px`; el.style.top = `${y}px`; };
  place($("badge"), cx - 38, cy - 38);
  if (nt) place($("ntc"), cx + nt[0], cy + nt[1]);
  btns.forEach((el, i) => {
    const x = R * Math.cos(ANG[i] * Math.PI / 180), y = R * Math.sin(ANG[i] * Math.PI / 180);
    el.dataset.x = cx + x - 26; el.dataset.y = cy + y - 26;
    place(el, cx + x - 26, cy + y - 26);
  });
  const b1x = R * Math.cos(ANG[0] * Math.PI / 180), b1y = R * Math.sin(ANG[0] * Math.PI / 180);
  place($("wrap"), cx + BOX_X, cy + b1y - 26 - 14);
  place($("link"), cx + b1x + 26, cy + b1y - 1); $("link").style.width = `${BOX_X - b1x - 26 + 18}px`;
  // p15: the rate box opens in the same place, its link from button 2
  const b2x = R * Math.cos(ANG[1] * Math.PI / 180), b2y = R * Math.sin(ANG[1] * Math.PI / 180);
  place($("rwrap"), cx + BOX_X, cy + b1y - 26 - 14);
  place($("link2"), cx + b2x + 26, cy + b2y - 1); $("link2").style.width = `${BOX_X - b2x - 26 + 18}px`;
  // s1: the SEND box opens in the same place, its link from button 3
  const b3x = R * Math.cos(ANG[2] * Math.PI / 180), b3y = R * Math.sin(ANG[2] * Math.PI / 180);
  place($("swrap"), cx + BOX_X, cy + b1y - 26 - 14);
  place($("link3"), cx + b3x + 26, cy + b3y - 1); $("link3").style.width = `${BOX_X - b3x - 26 + 18}px`;
  // s4: the NEEDS YOU deck opens in the same place, its link from button 4
  const b4x = R * Math.cos(ANG[3] * Math.PI / 180), b4y = R * Math.sin(ANG[3] * Math.PI / 180);
  place($("nwrap"), cx + BOX_X, cy + b1y - 26 - 14);
  place($("kwrap"), cx + BOX_X, cy + b1y - 26 - 14);   // s5: the hotkey box
  place($("link4"), cx + b4x + 26, cy + b4y - 1); $("link4").style.width = `${BOX_X - b4x - 26 + 18}px`;
  // s10: the CONFIG box opens in the same place, its link from button 5
  const b5x = R * Math.cos(ANG[4] * Math.PI / 180), b5y = R * Math.sin(ANG[4] * Math.PI / 180);
  place($("cwrap"), cx + BOX_X, cy + b1y - 26 - 14);
  place($("link5"), cx + b5x + 26, cy + b5y - 1); $("link5").style.width = `${BOX_X - b5x - 26 + 18}px`;
  // the MENU box opens in the same place, its link from button 6
  const b6x = R * Math.cos(ANG[5] * Math.PI / 180), b6y = R * Math.sin(ANG[5] * Math.PI / 180);
  place($("mwrap"), cx + BOX_X, cy + b1y - 26 - 14);
  place($("link6"), cx + b6x + 26, cy + b6y - 1); $("link6").style.width = `${BOX_X - b6x - 26 + 18}px`;
  // the ALARM box opens in the same place, its link from button 7
  const b7x = R * Math.cos(ANG[6] * Math.PI / 180), b7y = R * Math.sin(ANG[6] * Math.PI / 180);
  place($("awrap"), cx + BOX_X, cy + b1y - 26 - 14);
  place($("link7"), cx + b7x + 26, cy + b7y - 1); $("link7").style.width = `${BOX_X - b7x - 26 + 18}px`;
  setFly(layer !== "closed", true);
  const dpr = window.devicePixelRatio || 1, z = zoom || 1;
  // the badge's place in the window in device px; the window moves by its change, so the badge stays still on
  // screen when a layer opens or closes and when the zoom changes
  const px = [cx * z * dpr, cy * z * dpr];
  // a live reload of ui/ (update.rs) starts with no badgePx: the last one is kept for the session, or the window jumps
  if (!badgePx) try { badgePx = JSON.parse(sessionStorage.getItem("badgePx")); } catch (_) {}
  const moved = badgePx ? [px[0] - badgePx[0], px[1] - badgePx[1]] : [0, 0];
  badgeAt = [cx, cy]; badgePx = px; sessionStorage.setItem("badgePx", JSON.stringify(px));
  try {
    if (moved[0] || moved[1]) {
      const p = await win.outerPosition();
      await win.setPosition(new T.dpi.PhysicalPosition(Math.round(p.x - moved[0]), Math.round(p.y - moved[1])));
    }
    await win.setSize(new T.dpi.PhysicalSize(Math.ceil((maxx - minx) * z * dpr), Math.ceil((maxy - miny) * z * dpr)));
  } catch (_) {}
}

// the buttons fly out from the badge one after another, top to bottom, and back in the other order
function setFly(out, instant) {
  btns.forEach((el, i) => {
    const d = out ? i * 60 : (btns.length - 1 - i) * 40;
    el.style.transitionDelay = instant ? "0ms" : `${d}ms`;
    el.style.opacity = out ? (el.classList.contains("empty") ? String(0.85 - i * 0.15) : "1") : "0";
    el.style.pointerEvents = out ? "auto" : "none";
    const dx = badgeAt ? badgeAt[0] - 26 - Number(el.dataset.x || 0) : 0, dy = badgeAt ? badgeAt[1] - 26 - Number(el.dataset.y || 0) : 0;
    el.style.transform = out ? "none" : `translate(${dx}px, ${dy}px) scale(.3)`;
  });
}

async function go(next) {
  const was = layer;
  layer = next;
  document.body.classList.toggle("boxopen", next === "box");
  document.body.classList.toggle("ratesopen", next === "rates");
  $("b1").classList.toggle("on", next === "box");
  $("b2").classList.toggle("on", next === "rates");
  document.body.classList.toggle("sendopen", next === "send");
  $("b3").classList.toggle("on", next === "send");
  if (next === "send") sendOn(); else if (was === "send") sendOff();
  document.body.classList.toggle("needopen", next === "need");
  $("b4").classList.toggle("on", next === "need");
  if (next === "need") needOn(); else if (was === "need") needOff();
  document.body.classList.toggle("keyopen", next === "key");
  document.body.classList.toggle("configopen", next === "config");
  $("b5").classList.toggle("on", next === "config");
  if (next === "config") cfgOn(); else if (was === "config") cfgOff();
  document.body.classList.toggle("moreopen", next === "more");
  $("b6").classList.toggle("on", next === "more");
  if (next === "more") moreOn();
  document.body.classList.toggle("alarmopen", next === "alarm");
  $("b7").classList.toggle("on", next === "alarm");
  if (next === "alarm") alarmOn();
  if (next === "box") load();
  if (next === "rates") ratesOn(); else if (was === "rates") ratesOff();
  if (next === "closed") {           // fly back first, then shrink
    setFly(false, false);
    await new Promise((r) => setTimeout(r, 360));
    if (layer !== "closed") return;
    shown = "closed"; await fit();
  } else {
    shown = next; await fit();
    if (was === "closed") { setFly(false, true); requestAnimationFrame(() => requestAnimationFrame(() => setFly(true, false))); }
  }
}

async function poll() {
  try {
    last = JSON.parse(await invoke("status"));
    lastAt = new Date(); failedSince = null;
    localSeen = true; localOk = true;
    localName = ((last.bridges || []).find((b) => b.self) || {}).name || null;
  } catch (_) {
    failedSince = failedSince || Date.now();
    localOk = false;
  }
  show();
}

// p11: every bridge, from the boxes themselves (the owner's picks "C: bridges publish, avatar listens", "All, merged + picker")
const MACHINE_LIVE_S = 420;           // the bridge's keepalive (5 min) + 2 rounds: status.py MACHINE_LIVE_SECONDS
let keyErr = "";   // s5
let machines = null, signed = false, authError = "", localName = null, localSeen = false, localOk = false;
let packList = [], packCur = null, packMsg = "";   // hayaku avatar packs (below the right-click menu)
let follow = localStorage.getItem("follow") || "all";
function merged() {
  const now = Date.now();
  let rows = machines.map((m) => {
    const age = m.seenAt ? Math.max(0, (now - Date.parse(m.seenAt)) / 1000) : null;
    const self = !!localName && m.name === localName;
    // this PC's own bridge: /status answers or not, at once; the others: their record's age
    const online = self && localSeen ? localOk : !m.off && age != null && age < MACHINE_LIVE_S;
    return { name: m.name, self, online, seenAgoS: age == null ? null : Math.round(age), state: m.avatar || null, seenAt: m.seenAt || "" };
  });
  if (follow !== "all") rows = rows.filter((r) => r.name === follow);
  const live = rows.filter((r) => r.online);
  // the account's counts (sessions, inbox, plan): from the newest online record that carries them
  const acc = live.filter((r) => r.state && r.state.account).sort((a, b) => b.seenAt.localeCompare(a.seenAt))[0];
  const a = acc ? acc.state.account : {};
  const hosts = {};
  for (const r of live) for (const x of (r.state && r.state.hosts) || []) hosts[x.name] = x;
  return { merged: true, anyOffline: !rows.length || rows.some((r) => !r.online),
    status: live.some((r) => r.state && r.state.status === "in progress") ? "in progress" : "done",
    runs: live.reduce((n, r) => n + ((r.state && r.state.runs) || 0), 0),
    sessions: a.sessions || 0, inbox: a.inbox || 0, plan: a.plan || null, bridges: rows, hosts: Object.values(hosts) };
}
function show() {
  if (machines) render(merged(), false);
  else if (failedSince) render(null, true);
  else if (last) render(last, false);
  if (layer === "send") renderSend();   // s1: a box going online or offline shows in the BOX picker
  if (layer === "need") renderNeed();   // s4: the badge's count shows beside the deck's
  if (layer === "more") moreRender();   // the sign-in, the boxes and the pack line show in the MENU box
}
async function startFirebase() {
  try {
    const cfg = await invoke("fb_config");
    if (!cfg || !window.FB) return;                 // no firebase.json: this PC's bridge only, as before
    const user = await invoke("auth_get");
    if (!user) return;                              // not signed in: MENU > Sign in with Google
    FB.start(cfg, user,
      (j) => { signed = !!j; if (j) { authError = ""; invoke("auth_set", { json: j }).catch(() => {}); } else { machines = null; show(); } },
      (ms) => { machines = ms; show(); },
      (e) => { authError = String(e); show(); }, noticeGot);
  } catch (e) { authError = String(e); }
}
T.event.listen("auth", () => location.reload());     // signed in on the browser page: start with the stored user
T.event.listen("auth-error", (e) => { authError = String(e.payload); show(); });
T.event.listen("signout", async () => { if (window.FB) await FB.stop(); signed = false; machines = null; noticeClear(); show(); });
startFirebase();

async function load() {
  try {
    const l = await invoke("load");
    for (const [k, v] of [["cpu", l.cpu], ["ram", l.ram], ["gpu", l.gpu]]) {
      setText($(k), v == null ? "–" : `${v}%`);
      $(k + "b").style.transform = `scaleX(${(v || 0) / 100})`;
    }
  } catch (_) {}
}

// Size: one zoom value, set by the corner grip, the MENU box's SIZE row or Ctrl+wheel while the box has focus (the
// owner's words, 2026-11-11: "Drag corner, right-click menu and Ctrl+mouse scroll when focus"; "Zoom (keep shape)").
const ZMIN = 0.6, ZMAX = 2.0;
let zoom = Number(localStorage.getItem("zoom")) || 1;
function setZoom(z) {
  zoom = Math.round(Math.min(ZMAX, Math.max(ZMIN, z)) * 100) / 100;
  $("stage").style.zoom = zoom;
  localStorage.setItem("zoom", String(zoom));
  fit();
}
setZoom(zoom);

// the corner grip: the box keeps its shape, its width follows the pointer
const grip = $("grip");
let g = null;
grip.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  e.stopPropagation(); e.preventDefault();
  grip.setPointerCapture(e.pointerId);
  g = { x: e.screenX, z: zoom, w: $("wrap").getBoundingClientRect().width * (window.devicePixelRatio || 1) };
});
grip.addEventListener("pointermove", (e) => {
  if (!g) return;
  // screenX is in CSS pixels, g.w in device pixels: the grip stays under the pointer
  const z = g.z * (g.w + (e.screenX - g.x) * (window.devicePixelRatio || 1)) / g.w;
  if (Math.abs(z - zoom) >= 0.01) setZoom(z);
});
const gripEnd = (e) => { if (g) { g = null; try { grip.releasePointerCapture(e.pointerId); } catch (_) {} } };
grip.addEventListener("pointerup", gripEnd);
grip.addEventListener("pointercancel", gripEnd);

// Ctrl+wheel: 10% a notch, only while the box has focus; never the browser's own page zoom
window.addEventListener("wheel", (e) => {
  if (!e.ctrlKey) return;
  e.preventDefault();
  if (!document.hasFocus()) return;
  setZoom(zoom + (e.deltaY < 0 ? 0.1 : -0.1));
}, { passive: false });

let press = null;
document.addEventListener("mousedown", (e) => {
  if (e.button !== 0 || e.target === grip || e.target === ntGrip || e.target.closest(".btn.empty")) return;
  const rz = e.target.closest(".nctx, .ncards, .nfiles, .nthr");   // Q1 "(a) All": a box's drag edge resizes it, not the window
  if (rz) { const r = rz.getBoundingClientRect(); if (e.clientX > r.right - 18 && e.clientY > r.bottom - 18) return; }
  if (e.target.closest("select, textarea, option, input")) return;   // s1: the pickers and the message take the mouse, no drag (s10: the key field)
  if (e.target === $("nttext") && e.offsetX >= e.target.clientWidth) return;   // the bubble's scroll bar
  press = { x: e.screenX, y: e.screenY, t: e.target };
});
document.addEventListener("mousemove", (e) => {
  if (press && (Math.abs(e.screenX - press.x) > 4 || Math.abs(e.screenY - press.y) > 4)) {
    // catch up the few px the press moved before it counted as a drag, then let Windows move the window
    const r = window.devicePixelRatio || 1, dx = (e.screenX - press.x) * r, dy = (e.screenY - press.y) * r;
    press = null;
    win.outerPosition().then((p) => win.setPosition(new T.dpi.PhysicalPosition(Math.round(p.x + dx), Math.round(p.y + dy))))
      .finally(() => win.startDragging());
  }
});
document.addEventListener("mouseup", (e) => {
  if (!press || e.button !== 0) return;
  const t = press.t; press = null;
  if (t.closest("#ntc")) noticeClick(t);
  else if (t.closest("#badge")) go(layer === "closed" ? "menu" : "closed");
  else if (t.closest("#b1")) go(layer === "box" ? "menu" : "box");
  else if (t.closest("#rsync")) sync();
  else if (t.closest("#b2")) go(layer === "rates" ? "menu" : "rates");
  else if (t.closest("#b3")) go(layer === "send" ? "menu" : "send");
  else if (t.closest(".stabs button")) sendTab(t.closest(".stabs button").dataset.tab);
  else if (t.closest("#ssend")) sendVoice();
  else if (t.closest("#smic")) (vOn ? voiceOff(false) : voiceOn());
  else if (t.closest("#sopen")) { if (sRun) invoke("open_run", { id: sRun.id }).catch(() => {}); }
  else if (t.closest("#b4")) go(layer === "need" ? "menu" : "need");
  else if (t.closest("#b5")) go(layer === "config" ? "menu" : "config");
  else if (t.closest("#b6")) go(layer === "more" ? "menu" : "more");
  else if (t.closest("#b7")) go(layer === "alarm" ? "menu" : "alarm");
  else if (t.closest("#csave")) cfgSave();
  else if (t.closest("#kclear")) keySet("");
  else if (t.closest("#kclose")) go("menu");
  else if (t.closest("#nbox [data-act]")) needAct(t.closest("[data-act]"));
});
// The right-click menu is the MENU box now (the owner, 2026-12-09: "push everything in right click into a new ring
// bubble like CONFIG, the right click menu action sometime not work properly especially in wsl"). A right click opens
// the same box (in a text field it keeps the field's own menu: copy, paste).
document.addEventListener("contextmenu", (e) => {
  if (e.target.closest("textarea, input")) return;
  e.preventDefault();
  if (layer !== "more") go("more");
});
const M_SIZES = [["S", 0.8], ["M", 1.0], ["L", 1.3], ["XL", 1.6]];   // the owner's pick, 2026-11-11: "S M L XL"
let mInfo = null, mRm = null;   // mInfo: the avatar files, the hotkey, whether a sign-in file is there; mRm: the pack asked to remove
async function moreOn() {
  mRm = null; moreRender();
  packSync().then(() => { if (layer === "more") moreRender(); });
  try { mInfo = await invoke("menu_info"); } catch (_) { mInfo = null; }
  if (layer === "more") moreRender();
}
function moreRender() {
  if (layer !== "more") return;
  const bt = (act, label, o = {}) => `<button type="button" class="${o.cls || ""}${o.on ? " on" : ""}" data-m="${esc(act)}"${o.v != null ? ` data-v="${esc(o.v)}"` : ""}${o.off ? " disabled" : ""}>${esc(label)}</button>`;
  const info = mInfo || {};
  let h = `<div class="sk">SIZE</div><div class="sbt">${M_SIZES.map(([n, z]) => bt("size", `${n} ${Math.round(z * 100)}%`, { v: z, on: Math.abs(zoom - z) < 0.01 })).join("")}</div>`;
  h += `<div class="sk">FOLLOW</div><div class="sbt">${bt("follow", "All bridges", { v: "all", on: follow === "all" })}`
    + (machines || []).map((m) => bt("follow", m.name, { v: m.name, on: follow === m.name })).join("") + `</div>`;
  h += `<div class="sk">AVATAR (one picture per status)</div>`
    + (info.avatar || []).map(([k, label, now]) => `<div class="mrow"><span>${esc(label)} <i>${esc(now)}</i></span><div class="sbt">${bt("do", "PICK...", { v: "avatar-" + k, cls: "g" })}</div></div>`).join("")
    + `<div class="sbt">${bt("do", "OPEN FOLDER", { v: "avatar-open", cls: "g" })}${bt("do", "USE ROBOT", { v: "avatar-robot", cls: "g" })}</div>`;
  h += `<div class="sk">PACKS (on the bridge)</div>`;
  if (!packList.length) h += `<div class="sn">${signed ? "no pack on the bridge" : "not signed in: packs live on the bridge"}</div>`;
  for (const p of packList.slice(0, 40)) {
    h += mRm === p.id
      ? `<div class="sh">Remove the pack "${esc(p.name)}" from the bridge? Its pictures leave the bridge PC (EXPORT first to keep a copy). hayaku keeps the pictures it shows now.<div class="sbt">${bt("packrm2", "REMOVE", { v: p.id, cls: "r" })}${bt("packno", "CANCEL", { cls: "g" })}</div></div>`
      : `<div class="mrow"><span>${p.id === packCur ? "● " : ""}${esc(p.name)}</span><div class="sbt">${bt("pack", "USE", { v: p.id, on: p.id === packCur })}${bt("packrm", "REMOVE", { v: p.id, cls: "g" })}</div></div>`;
  }
  h += `<div class="sbt">${bt("packsave", "SAVE CURRENT AS PACK", { cls: "g" })}${bt("do", "EXPORT .hayaku...", { v: "pack-export", cls: "g" })}${bt("do", "IMPORT .hayaku...", { v: "pack-import", cls: "g" })}</div>`;
  if (packMsg) h += `<div class="sn ${packMsg.startsWith("✕") ? "bad" : "ok"}">${esc(packMsg)}</div>`;
  h += `<div class="sk">HOTKEY (opens SEND)</div><div class="mrow"><span>${esc(info.hotkey || "none")}</span><div class="sbt">${bt("do", "SET...", { v: "hotkey", cls: "g" })}</div></div>`;
  h += `<div class="sk">ACCOUNT</div><div class="mrow"><span>${signed ? "signed in" : "not signed in"}</span><div class="sbt">`
    + (signed ? bt("do", "SIGN OUT", { v: "signout", cls: "o" }) : bt("do", "SIGN IN WITH GOOGLE...", { v: "signin", off: mInfo && !info.canSignIn })) + `</div></div>`;
  if (!signed && mInfo && !info.canSignIn) h += `<div class="sn bad">no sign-in file (firebase.json) on this box</div>`;
  if (authError) h += `<div class="sn bad">${esc(String(authError).slice(0, 120))}</div>`;
  h += updRender(bt);
  h += `<div class="sk">HAYAKU</div><div class="sbt">${bt("do", "HIDE", { v: "hide", cls: "g" })}${bt("do", "QUIT", { v: "quit", cls: "r" })}</div>`;
  $("mbody").innerHTML = h;
  if (shown === "more") fit();
}
$("mbody").addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-m]"); if (!b || b.disabled) return;
  const act = b.dataset.m, v = b.dataset.v;
  if (act === "size") { setZoom(Number(v)); moreRender(); }
  else if (act === "follow") { follow = v; localStorage.setItem("follow", follow); show(); }
  else if (act === "pack") await packPick(v);
  else if (act === "packsave") await packSave();
  else if (act === "packrm") { mRm = v; moreRender(); }
  else if (act === "packno") { mRm = null; moreRender(); }
  else if (act === "packrm2") { mRm = null; await packRemove(v); }
  else if (act === "updcheck") await updCheck();
  else if (act === "updrun") await updRun();
  else if (act === "do") await invoke("menu_do", { id: v }).catch((err) => packSay("✕ " + String(err)));
  if (layer === "more") moreRender();
});
window.addEventListener("keydown", (e) => { if (e.key === "Escape" && layer === "more") { if (mRm) { mRm = null; moreRender(); } else go("menu"); } });

// UPDATE (the owner, 2026-12-09: "the polling I'll need to have a manual button to execute the trigger check, and the
// 5 mins I don't want it so trigger is manually"). CHECK runs one git fetch; when origin is ahead the MENU ring button
// says UPDATE READY; UPDATE runs update.ps1 (pull; a build and restart only when Rust files changed; ui/ reloads live).
let upd = { busy: false, info: null, msg: "" };
function updRing() {
  const ready = !!(upd.info && (upd.info.behind > 0 || upd.info.rust.length));
  $("b6").classList.toggle("upd", ready);
  $("b6").querySelector(".tag").textContent = ready ? "UPDATE READY" : "MENU";
}
function updRender(bt) {
  const i = upd.info;
  let h = `<div class="sk">UPDATE (checks only when you press CHECK)</div>`;
  let line = "not checked yet";
  if (i) line = i.behind ? `${i.behind} new on ${i.upstream}` + (i.rust.length ? ", Rust changed: rebuild + restart" : ", UI only: reloads live")
    : i.rust.length ? `up to date, but the exe is older: rebuild + restart` : `up to date (${i.head})`;
  h += `<div class="mrow"><span class="uline">${esc(line)}</span><div class="sbt">${bt("updcheck", upd.busy ? "..." : "CHECK", { cls: "g", off: upd.busy })}`
    + (i && (i.behind || i.rust.length) ? bt("updrun", "UPDATE", { off: upd.busy || i.running }) : "") + `</div></div>`;
  if (i) {
    if (i.rust.length) h += `<div class="sn">Rust changed since the exe's build: ${esc(i.rust.slice(0, 4).map((f) => f.replace("avatar/", "")).join(", "))}${i.rust.length > 4 ? ", ..." : ""}</div>`;
    for (const l of i.log) h += `<div class="sn">${esc(l)}</div>`;
    if (i.ahead) h += `<div class="sn bad">${i.ahead} local commit(s) not pushed: a fast-forward pull may refuse</div>`;
    if (i.dirty.length) h += `<div class="sn bad">${i.dirty.length} changed file(s) not committed: ${esc(i.dirty.slice(0, 3).join(", "))}</div>`;
    if (i.last) h += `<div class="sn ${i.last.includes("FAIL") ? "bad" : ""}">last: ${esc(i.last)}</div>`;
  }
  if (upd.msg) h += `<div class="sn ${upd.msg.startsWith("✕") ? "bad" : "ok"}">${esc(upd.msg)}</div>`;
  return h;
}
async function updCheck() {
  upd.busy = true; upd.msg = ""; moreRender();
  try { upd.info = await invoke("update_check"); } catch (e) { upd.info = null; upd.msg = "✕ " + String(e); }
  upd.busy = false; updRing();
}
async function updRun() {
  upd.busy = true; upd.msg = ""; moreRender();
  try { upd.msg = await invoke("update_run"); } catch (e) { upd.msg = "✕ " + String(e); }
  upd.busy = false;
}

// hayaku avatar packs (the owner's picks 2026-11-17: "B+file", "only pictures", "Local only"). The bridge keeps named
// sets of the four status pictures (bridge avatarpacks.py); the dashboard's Settings > hayaku avatar shows, shares and
// picks them. Here: the MENU box's PACKS list (a mark on the one followed), a pick, "Save current as pack",
// and a .hayaku file imported (menu or dropped on the badge) goes to the bridge too. Every 30 s, while signed in,
// hayaku asks which pack is picked; a new pick is loaded once (its id and time kept in localStorage).
let packMsgTimer = null, packBusy = false;   // packList, packCur, packMsg: declared with the sign-in state (the render reads them)
const PACK_MS = 30000;
const packBox = () => localName;
function packSay(text) {
  packMsg = text; clearTimeout(packMsgTimer);
  packMsgTimer = setTimeout(() => { packMsg = ""; show(); }, 20000);
  show();
}
async function packSync() {
  if (!signed || !window.FB || packBusy) return;
  packBusy = true;
  try {
    const r = await FB.packs(packBox(), { op: "list" });
    packList = r.packs || [];
    const cur = r.current && r.current.id ? r.current : null;
    packCur = cur ? cur.id : null;
    const key = cur ? `${cur.id}@${cur.at}` : "";
    if (cur && localStorage.getItem("pack.applied") !== key) {
      const g = await FB.packs(packBox(), { op: "get", id: cur.id });
      const name = await invoke("pack_apply", { zip: g.zip });
      localStorage.setItem("pack.applied", key);
      packSay(`● ${name}`);
    }
  } catch (e) { packSay("✕ " + String(e && e.message || e)); }
  finally { packBusy = false; }
}
async function packPut(zip, name) {
  const r = await FB.packs(packBox(), name ? { op: "put", zip, name } : { op: "put", zip });
  await FB.packs(packBox(), { op: "select", id: r.id });
  const l = await FB.packs(packBox(), { op: "list" });   // the pick's time: hayaku shows it already, so no load again
  if (l.current && l.current.id === r.id) localStorage.setItem("pack.applied", `${r.id}@${l.current.at}`);
  packList = l.packs || []; packCur = r.id;
  return r;
}
async function packPick(id) {
  if (!signed || !window.FB) return packSay("✕ sign in first: packs live on the bridge");
  try { await FB.packs(packBox(), { op: "select", id: String(id) }); await packSync(); }
  catch (err) { packSay("✕ " + String(err && err.message || err)); }
}
async function packSave() {
  if (!signed || !window.FB) return packSay("✕ sign in first: packs live on the bridge");
  try {
    const d = new Date(), p2 = (n) => String(n).padStart(2, "0");
    const name = `hayaku ${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
    await packPut(await invoke("pack_current"), name);
    packSay(`● saved as "${name}" (rename it on the dashboard)`);
  } catch (err) { packSay("✕ save: " + String(err && err.message || err)); }
}
T.event.listen("pack-upload", async (e) => {
  const { name, zip } = e.payload || {};
  if (!signed || !window.FB) return packSay(`● ${name} (shown here only: sign in to add it to the bridge)`);
  try { await packPut(zip); packSay(`● ${name}, added to the bridge`); }
  catch (err) { packSay(`● ${name} shown; ✕ not added to the bridge: ${String(err && err.message || err)}`); }
});
T.event.listen("pack-msg", (e) => packSay(String(e.payload)));
// PACKS > REMOVE (the owner's pick 2026-11-18 "both"): the MENU box asked to confirm first; the bridge deletes it
async function packRemove(pid) {
  if (!signed || !window.FB) return packSay("✕ sign in first: packs live on the bridge");
  const id = String(pid), name = ((packList || []).find((p) => p.id === id) || {}).name || id;
  try {
    await FB.packs(packBox(), { op: "delete", id });
    const l = await FB.packs(packBox(), { op: "list" });
    packList = l.packs || []; packCur = l.current && l.current.id ? l.current.id : null;
    packSay(`● removed "${name}"`);
  } catch (err) { packSay("✕ remove: " + String(err && err.message || err)); }
}
setInterval(packSync, PACK_MS);
setTimeout(packSync, 5000);   // after the sign-in and the boxes start

// Avatar per status (plan b73e97ad p7; the owner's picks: "Your files + built-in fallback", config "All 3"). The images
// come from the avatar folder as data URLs (avatar.rs); a status with none, or a broken one, shows the robot.
let avatars = {}, faceNow = null, faceSrc = null;
// The owner's pick (2026-11-11, Optimize): "Move 10 s, then rest". The robot moves for 10 s after a status change or a
// hover on the badge, then holds still (no frames drawn at all while it rests). Your own GIFs keep playing.
const REST_MS = 10000;
let restTimer = null;
function wake() {
  $("face").classList.remove("rest");
  clearTimeout(restTimer);
  restTimer = setTimeout(() => $("face").classList.add("rest"), REST_MS);
}
$("badge").addEventListener("mouseenter", wake);
function showFace(key) {
  // p8 fix 5: an image is a file link (Tauri asset protocol, the avatar folder only), not base64 text in memory
  const path = avatars[key] || null;
  const src = path ? T.core.convertFileSrc(path) + "?v=" + (avatars.stamp || 0) : null;
  if (key === faceNow && src === faceSrc) return;   // same picture: keep the gif running, never restart it
  faceNow = key; faceSrc = src;
  wake();
  const f = $("face");
  if (!src) { f.innerHTML = ROBOT[key]; f.dataset.src = "robot"; return; }
  const img = new Image();
  img.className = avatars.fit === "contain" ? "contain" : "";
  img.alt = key;
  img.onerror = () => { f.innerHTML = ROBOT[key]; f.dataset.src = "robot (broken file)"; };
  img.src = src;
  f.replaceChildren(img); f.dataset.src = "file";
}
async function loadAvatars() {
  try { avatars = await invoke("avatars"); } catch (_) { avatars = {}; }
  faceNow = null;                                     // redraw with the new files
  if (last || failedSince || machines) show(); else showFace("done");
}
T.event.listen("avatars", loadAvatars);
// a file dropped on the window: avatar.rs asks which status it is for
T.event.listen("tauri://drag-drop", (e) => {
  const p = e.payload && e.payload.paths && e.payload.paths[0];
  if (p) invoke("drop_ask", { path: p }).catch(() => {});
});
loadAvatars();
poll();
setInterval(poll, 5000);
// p8 fix 3: CPU, RAM and GPU are read only while the box is open (nobody sees them otherwise)
// p14 F2 (owner pick 2026-11-12): CPU/RAM/GPU every 5 s, not 2 s (box open measured 3.5-6.2% of one core in p13)
setInterval(() => { if (layer === "box") load(); }, 5000);

// Button 2: the rate box (plan b73e97ad p15). The owner's words (2026-11-11): "I want the second button is my rate board,
// only need gold bar (SJC), USD (vietcombank and hsbc), change rate calculated from last sync and a sync button".
// Picks: SJC from "giavang.net"; the change from "The sync before" (the newest saved record minus the one before it,
// same source). Sync asks only these 3 sources through the dashboard Worker (main.rs price) and saves them as the Rates
// tab does (web/src/moneyData.ts): a source unchanged since its last record writes nothing; at most one sync every 5
// minutes (the owner's rule, 2026-11-01: "the sync must constraint the 5 mins between each sync so not spam my
// firestore"); one error line per source (the owner's rule). The records are listened to only while the box is open.
const GAP_MS = 5 * 60 * 1000;
const RSRC = [
  { id: "giavang", kind: "gold", label: "SJC", short: "SJC", path: "/api/gold/giavang" },
  { id: "vcb", kind: "fx", label: "Vietcombank", short: "VCB", path: "/api/fx/vcb" },
  { id: "hsbc", kind: "fx", label: "HSBC", short: "HSBC", path: "/api/fx/hsbc" },
];
let rfx = null, rgold = null, rerrs = {}, rbusy = false, rtick = null, rHtml = null, rFirebaseErr = "";
const fxOf = (d) => d.sourceId ?? "vcb", goldOf = (d) => d.sourceId ?? "typed";
const savedAt = (d) => d.savedAt || d.enteredAt || "";
// the newest two records of one source, newest first
function pair(src) {
  const list = src.kind === "fx" ? (rfx || []).filter((d) => fxOf(d) === src.id) : (rgold || []).filter((d) => goldOf(d) === src.id);
  return list.sort((a, b) => savedAt(b).localeCompare(savedAt(a))).slice(0, 2);
}
// buy and sell of one record: USD at Vietcombank cash buy (else transfer), as the Rates tab values it; gold per lượng
function bs(src, d) {
  if (!d) return null;
  if (src.kind === "gold") return { buy: d.buy, sell: d.sell };
  const u = (d.rates || {}).USD || {};
  return { buy: u.buy ?? u.transfer ?? null, sell: u.sell ?? null };
}
const nf0 = (n) => Math.round(n).toLocaleString("en-US");
const tr = (n) => (n / 1e6).toFixed(1);            // triệu đồng
function cell(src, now, prev) {
  if (now == null) return `<b>—</b><i class="eq">&nbsp;</i>`;
  const val = src.kind === "gold" ? tr(now) : nf0(now);
  if (prev == null) return `<b>${val}</b><i class="eq">no sync before</i>`;
  const d = now - prev, pc = prev ? (d / prev) * 100 : 0;
  const amt = src.kind === "gold" ? (Math.abs(d) / 1e6).toFixed(1) : nf0(Math.abs(d));
  const [cls, ar] = d > 0 ? ["up", "▲"] : d < 0 ? ["dn", "▼"] : ["eq", "="];
  return `<b>${val}</b><i class="${cls}">${ar} ${amt} · ${d >= 0 ? "+" : "−"}${Math.abs(pc).toFixed(2)}%</i>`;
}
const hm = (iso) => (iso ? new Date(iso).toTimeString().slice(0, 5) : "—");
const dayOr = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso), t = new Date();
  // today: the time; an earlier day: its date and time (two syncs on one earlier day stay apart)
  return d.toDateString() === t.toDateString() ? hm(iso) : `${String(d.getDate()).padStart(2, "0")}-${String(d.getMonth() + 1).padStart(2, "0")} ${hm(iso)}`;
};
function lastSyncAt() {
  // the newest saved record of the 3 sources, or this avatar's own last try (a failed sync counts too)
  const own = Number(localStorage.getItem("ratesLastSync")) || 0;
  const rec = Math.max(0, ...RSRC.map((s) => Date.parse(savedAt(pair(s)[0] || {})) || 0));
  return Math.max(own, rec);
}
function renderRates() {
  if (layer !== "rates") return;
  setText($("rclock"), new Date().toTimeString().slice(0, 8));
  let h = "";
  if (!window.FB || !FB.signedIn()) {
    h = `<div class="rerr">${esc(rFirebaseErr || "Not signed in: MENU > Sign in with Google to see your saved rates.")}</div>`;
  } else if (!rfx || !rgold) {
    h = `<div class="rnote">loading your saved rates…</div>`;
  } else {
    h += `<div class="rhead"><span>buy</span><span>sell</span></div>`;
    const sec = (t) => `<div class="rsec">${t}</div>`;
    const line = (src) => {
      const [a, b] = pair(src), x = bs(src, a), y = bs(src, b);
      return `<div class="rrow"><span class="n">${esc(src.label)}</span><span class="c">${cell(src, x && x.buy, y && y.buy)}</span><span class="c">${cell(src, x && x.sell, y && y.sell)}</span></div>`;
    };
    h += sec("GOLD BAR SJC · triệu đ / lượng") + line(RSRC[0]);
    h += sec("USD · đ") + line(RSRC[1]) + line(RSRC[2]);
    for (const s of RSRC) if (rerrs[s.id]) h += `<div class="rerr">${esc(rerrs[s.id])}</div>`;
    const spans = RSRC.map((s) => { const [a, b] = pair(s); return `${s.short} ${b ? dayOr(savedAt(b)) : "—"} → ${a ? dayOr(savedAt(a)) : "—"}`; });
    h += `<div class="rnote">▲▼ = change from the sync before (${esc(spans.join(", "))})</div>`;
  }
  if (h !== rHtml) { $("rrows").innerHTML = rHtml = h; fit(); }
  // the Sync button: greyed with a countdown inside the 5-minute gap
  const wait = lastSyncAt() + GAP_MS - Date.now(), btn = $("rsync");
  const ok = !!(window.FB && FB.signedIn() && rfx && rgold);
  const inGap = wait > 0;
  btn.disabled = rbusy || inGap || !ok;
  setText(btn, rbusy ? "SYNC…" : inGap ? `SYNC ${Math.floor(wait / 60000)}:${String(Math.floor(wait / 1000) % 60).padStart(2, "0")}` : "SYNC");
  const n = RSRC.filter((s) => pair(s)[0]).length, last = lastSyncAt();
  setText($("rlast"), inGap ? `next sync after ${hm(new Date(last + GAP_MS).toISOString())}` : last ? `last sync ${dayOr(new Date(last).toISOString())} · ${n} sources` : "");
}
function ratesOn() {
  rHtml = null;
  if (window.FB && FB.signedIn())
    FB.ratesOpen({ fx: ["vcb", "hsbc"], gold: ["giavang"] }, (fx, gold) => { rfx = fx; rgold = gold; renderRates(); },
      (e) => { rFirebaseErr = `Firestore: ${e}`; renderRates(); });
  renderRates();
  clearInterval(rtick); rtick = setInterval(renderRates, 1000);   // the clock and the countdown, only while open
}
function ratesOff() { clearInterval(rtick); rtick = null; if (window.FB) FB.ratesClose(); rfx = rgold = null; }
async function sync() {
  if (rbusy || Date.now() < lastSyncAt() + GAP_MS) { renderRates(); return; }   // inside the gap: nothing asked or written
  rbusy = true; localStorage.setItem("ratesLastSync", String(Date.now())); renderRates();
  const at = new Date().toISOString();
  await Promise.all(RSRC.map(async (s) => {
    const [latest] = pair(s);
    try {
      const body = JSON.parse(await invoke("price", { path: s.path }));
      const same = s.kind === "fx"
        ? latest && JSON.stringify(sortKeys(latest.rates)) === JSON.stringify(sortKeys(body.rates))
        : latest && latest.buy === body.buy && latest.sell === body.sell && JSON.stringify(sortKeys(latest.ring ?? null)) === JSON.stringify(sortKeys(body.ring ?? null));
      if (!same) await (s.kind === "fx" ? FB.saveFx(body, s.id) : FB.saveGold(body));   // unchanged: nothing written
      delete rerrs[s.id];
    } catch (e) {
      rerrs[s.id] = `${s.label}: ${String(e).replace(/^Error: /, "")} at ${hm(at)}${latest ? ` (shows ${dayOr(savedAt(latest))} rate)` : ""}`;
    }
  }));
  rbusy = false; rHtml = null; renderRates();
}
// Firestore hands maps back with their keys sorted; compare with sorted keys (moneyData.ts same())
function sortKeys(v) {
  if (!v || typeof v !== "object" || Array.isArray(v)) return v;
  return Object.fromEntries(Object.keys(v).sort().map((k) => [k, sortKeys(v[k])]));
}

// Button 3: the SEND box (plan c5cb9485 s1). The owner's words (2026-11-13): "the third node will be the interaction
// place where I can send the message through the avatar, choose the target, the models, the session belong to targeted
// box". Picks: "Two tabs" (NEW = a folder of the box, CONTINUE = a session of the box), "+ effort + mode", layout
// "Approve, CONTINUE first" (it opens on the last used tab and session). Models and efforts are the bridge's exact lists
// (runs.py MODELS, EFFORTS; the owner's rule "I want exact option"; opus-5-5 + medium when nothing was picked before).
// The box's sessions are asked once when the box opens or the picked box changes (box closed = nothing read). Send
// writes the command to the picked box (s2, below).
// the model lists come from each box's bridge (status.py providers; the owner, 2026-12-09: "A: each bridge publishes its
// list"): no copy is kept here
const MODES = [["manual", "Manual"], ["auto", "Auto"]];
// s15 (the owner, 2026-12-01: "box -> provider (local, claude or cloud) -> model -> effort"; pick "A: provider buttons"):
// each box's provider and each box + provider's model and effort are the owner's own last picks; a first use has none, and
// nothing is sent without them (exact model rule). With LOCAL the models are the picked box's own.
const PROVS = [["local", "LOCAL"], ["claude", "CLAUDE"], ["cloud", "CLOUD"]];
let sp = Object.assign({ tab: "cont", box: "", mode: "manual", folder: "", session: "" }, JSON.parse(localStorage.getItem("send") || "{}"));
if (!sp.picks) {   // the picks kept before s15 were Claude's on the last used box
  sp.prov = {}; sp.picks = {};
  if (sp.box && sp.model) { sp.prov[sp.box] = "claude"; sp.picks[sp.box + "|claude"] = { model: sp.model, effort: sp.effort || "" }; }
  delete sp.model; delete sp.effort;
}
let sSessions = null, sSessErr = "", sSessFor = "", sTick = null;
const saveSp = () => localStorage.setItem("send", JSON.stringify(sp));
const opt = (v, label, on) => `<option value="${esc(v)}"${on ? " selected" : ""}>${esc(label)}</option>`;
function setOpts(el, html) { if (el.innerHTML !== html) el.innerHTML = html; }
const ago = (iso) => {
  const s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  return !iso ? "" : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`;
};
const base = (p) => String(p || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop();
function sendBoxes() {
  const now = Date.now();
  return (machines || []).map((m) => {
    const age = m.seenAt ? (now - Date.parse(m.seenAt)) / 1000 : null;
    const self = !!localName && m.name === localName;
    return { name: m.name, online: self && localSeen ? localOk : !m.off && age != null && age < MACHINE_LIVE_S, folders: m.folders || [], state: m.avatar || null };
  });
}
// what the picked box's bridge says it has (status.py providers); an older bridge says nothing: Claude stays as before
function sendProvs(box) {
  const st = (box && box.state) || {}, old = "update this box's bridge";
  const p = st.providers || {}, on = (k) => !!(p[k] && p[k].ok && Array.isArray(p[k].models));
  // a bridge older than the published lists has nothing to pick from: each provider says so
  return Object.fromEntries(["local", "claude", "cloud"].map((k) => [k, { ok: on(k), why: on(k) ? "" : (p[k] && p[k].why) || old, models: on(k) ? p[k].models : [] }]));
}
// the picked provider, its models and the picked model's efforts (null: the box did not say); picks no longer there count as none
function sendPick(box) {
  const provs = sendProvs(box), prov = box && provs[sp.prov[box.name]] && provs[sp.prov[box.name]].ok ? sp.prov[box.name] : "";
  const models = prov ? provs[prov].models : [];
  const p = prov ? sp.picks[box.name + "|" + prov] || {} : {}, m = models.find((x) => x.name === p.model);
  const efforts = m ? m.efforts || null : [];
  return { provs, prov, models, model: m ? m.name : "", server: m ? m.server || "" : "", efforts, effort: m && efforts && efforts.includes(p.effort) ? p.effort : "" };
}
function setPick(f) {
  const box = sendBoxes().find((b) => b.name === sp.box), prov = box && sendPick(box).prov;
  if (!prov) return;
  sp.picks[box.name + "|" + prov] = f(sp.picks[box.name + "|" + prov] || {});
  saveSp(); sNote = ""; renderSend(); fit();
}
function renderSend() {
  if (layer !== "send") return;
  const bs = sendBoxes();
  if (!bs.some((b) => b.name === sp.box) && bs.length) { sp.box = (bs.find((b) => b.online) || bs[0]).name; saveSp(); }
  const box = bs.find((b) => b.name === sp.box);
  setOpts($("sbx"), bs.length ? bs.map((b) => opt(b.name, `${b.name} (${b.online ? "online" : "offline"})`, b.name === sp.box)).join("")
    : opt("", !signed ? "not signed in" : machines === null ? "loading boxes..." : "no box yet", true));
  const pk = sendPick(box);
  setOpts($("sprov"), PROVS.map(([v, l]) => `<button type="button" data-v="${v}"${pk.provs[v].ok ? "" : " disabled"} class="${v === pk.prov ? "on" : ""}">${l}</button>`).join(""));
  setOpts($("sprovn"), PROVS.filter(([v]) => !pk.provs[v].ok).map(([v, l]) => esc(`${l} off: ${pk.provs[v].why}`)).join("<br>"));
  setOpts($("smodel"), opt("", pk.prov ? "pick a model" : "pick a provider first", !pk.model) + pk.models.map((m) => opt(m.name, m.name, m.name === pk.model)).join(""));
  setOpts($("seffort"), !pk.model ? `<button type="button" disabled>pick a model first</button>`
    : pk.efforts && pk.efforts.length ? pk.efforts.map((x) => `<button type="button" data-v="${esc(x)}" class="${x === pk.effort ? "on" : ""}">${esc(x)}</button>`).join("")
    : `<button type="button" disabled>${pk.efforts ? "none" : "not known"}</button>`);
  setText($("seffortn"), !pk.model || pk.prov !== "local" ? "" : !pk.efforts ? "the box did not say: no send"
    : pk.efforts.length ? "this model has: " + pk.efforts.join(", ") : "no thinking: no effort to set");
  // a session is Claude's: with another provider the message starts new; a local run has no folder and no mode
  const local = pk.prov === "local";
  $("scont").disabled = local;
  if (local && sp.tab === "cont") { sp.tab = "new"; saveSp(); }
  setOpts($("smode"), MODES.map(([v, l]) => opt(v, l, v === sp.mode)).join(""));
  const fs = box ? box.folders : [];
  // the folder's path is the value: two folders can share one name (engineering-reference twice on the PC)
  if (fs.length && !fs.some((f) => f.path === sp.folder)) { sp.folder = fs[0].path; saveSp(); }
  setOpts($("sfolder"), fs.length ? fs.map((f) => opt(f.path, `${f.workType} \u00b7 ${f.path}`, f.path === sp.folder)).join("")
    : opt("", "no folder on this box", true));
  let ss;
  if (sSessErr) ss = opt("", sSessErr, true);
  else if (!sSessions) ss = opt("", "loading sessions...", true);
  else if (!sSessions.length) ss = opt("", "no session on this box", true);
  else {
    if (!sSessions.some((x) => x.id === sp.session)) { sp.session = sSessions[0].id; saveSp(); }
    ss = sSessions.map((x) => opt(x.id, `${(x.title || x.firstPrompt || x.id).slice(0, 48)} \u00b7 ${base(x.cwd)} \u00b7 ${ago(x.lastAt)}`, x.id === sp.session)).join("");
  }
  setOpts($("ssess"), ss);
  $("snew").classList.toggle("on", sp.tab === "new"); $("scont").classList.toggle("on", sp.tab === "cont");
  $("ssearch").classList.toggle("on", sp.tab === "search");
  $("sfolderk").hidden = sp.tab !== "new" || local; $("ssessk").hidden = sp.tab !== "cont";
  // s9 SEARCH tab (the owner's pick "A: SEARCH tab"): Gemini needs only the box; model, effort and mode are hidden
  const srch = sp.tab === "search";
  for (const id of ["sprovk", "smodelk", "seffortk"]) $(id).hidden = srch;
  $("smodek").hidden = srch || local;
  const ph = srch ? "ask the web (Gemini Flash + Google Search)..." : "message to the picked box...";
  if ($("smsg").placeholder !== ph) $("smsg").placeholder = ph;
  setText($("ssend"), srch ? "SEARCH" : "SEND");
  sendReady();
  setText($("sclock"), hhmmss(new Date()));
}
async function loadSessions() {
  const name = sp.box; sSessFor = name; sSessions = null; sSessErr = ""; renderSend();
  if (!name) return;
  try {
    if (!window.FB || !FB.signedIn()) throw new Error("not signed in: MENU > Sign in with Google");
    const rows = await FB.sessions(name);
    if (sSessFor !== name) return;
    sSessions = rows;
  } catch (e) { if (sSessFor === name) sSessErr = String(e.message || e).slice(0, 80); }
  renderSend(); if (shown === "send") fit();
}
function sendTab(t) { sp.tab = ["new", "search"].includes(t) ? t : "cont"; saveSp(); renderSend(); fit(); }
function sendOn() { renderSend(); loadSessions(); sTick = setInterval(() => setText($("sclock"), hhmmss(new Date())), 1000); watchOn(); }
function sendOff() { clearInterval(sTick); sTick = null; sSessions = null; sSessFor = ""; watchOff(); voiceOff(false); }
$("sbx").addEventListener("change", (e) => { sp.box = e.target.value; saveSp(); loadSessions(); });
$("sprov").addEventListener("click", (e) => {
  const v = e.target.dataset && e.target.dataset.v;
  if (!v || e.target.disabled) return;
  sp.prov[sp.box] = v; saveSp(); sNote = ""; renderSend(); fit();
});
$("smodel").addEventListener("change", (e) => setPick(() => ({ model: e.target.value, effort: "" })));
$("seffort").addEventListener("click", (e) => { const v = e.target.dataset && e.target.dataset.v; if (v) setPick((p) => ({ ...p, effort: v })); });
for (const [id, k] of [["smode", "mode"], ["sfolder", "folder"], ["ssess", "session"]])
  $(id).addEventListener("change", (e) => { sp[k] = e.target.value; saveSp(); sNote = ""; sendReady(); });

// s2: the send path. NEW writes a start command (machine, folder, prompt), CONTINUE a message command (machine,
// sessionId, cwd, prompt), shaped as the dashboard writes them (web/src/data.ts startRun, sendMessage), with the picked
// exact model and effort. The command goes to the picked box: through its
// data API (FB.send). The box's bridge runs it as it runs the page's commands.
let sSending = false, sLast = null, sNote = "";
const newCmdId = () => crypto.randomUUID().replace(/-/g, "").slice(0, 20);
function sendWhy() {
  if (!window.FB || !FB.signedIn()) return "not signed in";
  const box = sendBoxes().find((b) => b.name === sp.box);
  if (!box) return "pick a box";
  if (sp.tab !== "search") {   // s15: no pick, no send (exact model rule)
    const pk = sendPick(box);
    if (!pk.prov) return "pick a provider";
    if (!pk.model) return "pick a model";
    if (!pk.efforts) return "efforts not known";
    if (pk.efforts.length && !pk.effort) return "pick an effort";
    if (pk.prov === "local") return $("smsg").value.trim() ? "" : "write a message";
  }
  if (sp.tab === "new" && !box.folders.some((f) => f.path === sp.folder)) return "pick a folder";
  if (sp.tab === "cont" && !(sSessions || []).some((x) => x.id === sp.session)) return "pick a session";
  if (!$("smsg").value.trim()) return sp.tab === "search" ? "write a question" : "write a message";
  return "";
}
function sendReady() {
  const why = sSending ? "sending..." : sendWhy();
  $("ssend").disabled = !!why;
  setText($("snote"), sNote || why);
}
function sendCommand() {
  const prompt = $("smsg").value.trim(), id = newCmdId(), at = new Date().toISOString();
  // s9: a search (the owner's words, 2026-11-14: "Search box go to both send box and dashboard and count as a run"):
  // the box's bridge asks Gemini Flash with Google Search (bridge search.py); no model, effort or mode
  if (sp.tab === "search") return { id, action: "search", machine: sp.box, prompt, status: "new", createdAt: at };
  const pk = sendPick(sendBoxes().find((b) => b.name === sp.box));
  // s15: a local run is the box's own model with the picked effort (none when the model has none), a prompt and an answer
  if (pk.prov === "local") return { id, action: "local", machine: sp.box, model: pk.model, ...(pk.server === "vllm" ? { server: "vllm" } : {}), ...(pk.effort ? { effort: pk.effort } : {}), prompt, status: "new", createdAt: at };
  const run = { model: pk.model, effort: pk.effort, mode: sp.mode };   // mode per message (the owner's pick, s2)
  if (sp.tab === "new") return { id, action: "start", machine: sp.box, folder: sp.folder, prompt, status: "new", createdAt: at, ...run };
  const x = sSessions.find((s) => s.id === sp.session);
  return { id, action: "message", machine: sp.box, sessionId: x.id, cwd: x.cwd || "", prompt, status: "new", createdAt: at, ...run };
}
async function send() {
  if (sSending || sendWhy()) return;
  const c = sendCommand();
  sSending = true; sNote = ""; sendReady();
  try {
    const via = await FB.send(sp.box, c);
    sLast = { ...c, via }; $("smsg").value = "";
    sRun = { id: c.id, box: c.machine, model: c.model || (c.action === "search" ? "gemini" : ""), sentAt: c.createdAt, status: "new" }; sRunText = ""; saveRun(); watchOn();
    sNote = `sent to ${c.machine} (${via}) \u00b7 ${c.id}`;
  } catch (e) { sNote = "not sent: " + String(e.message || e).slice(0, 70); }
  sSending = false; sendReady();
}
$("smsg").addEventListener("input", () => { sNote = ""; sendReady(); });

// s3: the sent message's state and the head of its reply (the owner's pick, round 1: "State + reply head": queued /
// running / done, the first 3 lines of the reply, Open on dashboard). The last sent run is kept (localStorage), so the
// box reopens on it. Asked every 3 s, and only while the box is open and the run has not ended (box closed = nothing
// read); the reply is the box's own text of the run (/text: live while running, the result once ended).
const ENDED = ["done", "failed", "stopped", "cancelled"];
const STATE = { new: "QUEUED", waiting: "WAITING (session busy)", running: "RUNNING", done: "DONE", failed: "FAILED",
  stopped: "STOPPED", cancelled: "CANCELLED", paused: "PAUSED", stopping: "STOPPING" };
let sRun = JSON.parse(localStorage.getItem("sendRun") || "null"), sRunText = "", sWatch = null, sAsking = false;
const saveRun = () => localStorage.setItem("sendRun", JSON.stringify(sRun));
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function renderRun() {
  const el = $("sstate");
  if (!sRun) { if (!el.hidden) { el.hidden = true; fit(); } return; }
  const st = sRun.status || "new", from = sRun.startedAt || sRun.sentAt, to = sRun.endedAt ? Date.parse(sRun.endedAt) : Date.now();
  const cls = st === "done" ? "ok" : ENDED.includes(st) ? "bad" : st === "running" ? "v" : "o";
  const h = `<span class="${cls}">\u25cf ${esc(STATE[st] || st.toUpperCase())}</span> \u00b7 ${esc(String(sRun.model || "").replace("claude-", ""))}`
    + ` \u00b7 ${esc(sRun.box)}${from ? " \u00b7 " + mmss(Math.max(0, (to - Date.parse(from)) / 1000)) : ""}`
    + (sRun.firstTokenMs != null ? ` \u00b7 first token ${(sRun.firstTokenMs / 1000).toFixed(1)} s` : "");
  if ($("sst").innerHTML !== h) $("sst").innerHTML = h;
  // s9: a search's reply leaves out its "Sources:" list; the links show on their own line, by site name; a failed
  // run shows why (a search with no key: "No Gemini key: set GEMINI_API_KEY in Config ...")
  const lines = String(sRunText || "").split(/\n\s*Sources:\s*\n/)[0].split(/\r?\n/).map((x) => x.trim()).filter(Boolean).slice(0, 3);
  const srcs = (sRun.sources || []).map((x) => x.title);
  let r = sRun.error && st === "failed" ? `<span class="rk">why:</span> <span class="bad">${esc(sRun.error.slice(0, 160))}</span>`
    : lines.length ? `<span class="rk">reply:</span> ${window.MD ? window.MD(lines.join("\n"), () => null, true) : lines.map(esc).join("<br>")}` : `<span class="rk">reply:</span> <span class="k">${st === "done" ? "none" : "\u2026"}</span>`;
  if (srcs.length) r += `<br><span class="rk">sources:</span> ${srcs.slice(0, 2).map(esc).join(" \u00b7 ")}${srcs.length > 2 ? ` \u00b7 +${srcs.length - 2}` : ""}`;
  if ($("srep").innerHTML !== r) $("srep").innerHTML = r;
  if (el.hidden) { el.hidden = false; fit(); } else if (shown === "send") fit();
}
async function askRun() {
  if (!sRun || sAsking || !window.FB || !FB.signedIn()) return;
  sAsking = true;
  try {
    const c = await FB.runState(sRun.box, sRun.id);
    if (c) Object.assign(sRun, { status: c.status, startedAt: c.startedAt || null, endedAt: c.endedAt || null, model: c.model || sRun.model,
      firstTokenMs: c.firstTokenMs ?? null, sources: c.sources || null, error: c.error || "" });   // s9: first token, links, why it failed
    const ended = ENDED.includes(sRun.status);
    if (sRun.status === "running" || ended) {
      const t = await FB.runText(sRun.box, sRun.id, !ended).catch(() => null);
      if (t && typeof t.text === "string") sRunText = t.text;
    }
    saveRun();
    if (ended) watchOff();
  } catch (_) {}
  sAsking = false;
  if (layer === "send") renderRun();
}
function watchOn() {
  renderRun();
  if (!sRun || sWatch || layer !== "send") return;
  askRun();
  if (!ENDED.includes(sRun.status) || !sRunText) sWatch = setInterval(askRun, 3000);
}
function watchOff() { clearInterval(sWatch); sWatch = null; }

// Button 4: the NEEDS YOU deck (plan c5cb9485 s4). The owner's words (2026-11-13): "Do a deep research for virtual
// assistant to plan any new design for the 4th node"; round 2: "I want to see the preview like this inbox feature, can
// you make it?"; round 3: "Approve v2" (after-n4-v2.png); batches "One at a time". Each waiting ask (inbox status open,
// every box, oldest first) shows like the dashboard inbox (web/src/Inbox.tsx, Example.tsx): the question, its context,
// option cards with their pictures, drawings, code or drafts, REC on the recommended one, a note, Answer and Open on
// dashboard. A batch walks one question at a time: each answer is saved as the page saves it (draft + thread), and all
// answers go together at the end (data.ts saveDraft, sendBatch). A tool ask from a run shows its call with Allow / Deny.
// The answer is the same write the page makes, on the box that holds the ask. Read only while the deck is open.
let nItems = null, nErr = "", nKey = "", nQ = {}, nSel = {}, nBusy = false, nSay = "", nSayBad = false;
let nHtml = null, nActHtml = null, nPgHtml = null, nCur = null, nFull = [];
const nPicSrc = new Map(), nPlans = new Map();
const NKIND = { suggestion: "suggestion", result: "result to review", approval: "tool call from a run" };
const nOpen = (q) => q.status === "open";
const nKeyOf = (b) => `${b[0]._box}|${b[0].batchId || b[0].id}`;
function nAsks() {
  const g = new Map();
  for (const i of nItems || []) { const k = `${i._box}|${i.batchId || i.id}`; if (!g.has(k)) g.set(k, []); g.get(k).push(i); }
  return [...g.values()].map((b) => b.sort((a, c) => (a.batchIndex ?? 0) - (c.batchIndex ?? 0)))
    .sort((a, b) => String(a[0].createdAt).localeCompare(String(b[0].createdAt)));   // oldest first
}
function nNow() {
  const list = nAsks();
  let i = list.findIndex((b) => nKeyOf(b) === nKey);
  if (i < 0) { i = 0; nKey = list.length ? nKeyOf(list[0]) : ""; }
  const b = list[i] || null;
  if (!b) return { list, i, b: null, k: 0, q: null };
  let k = nQ[nKey];
  if (k == null || k >= b.length) { k = Math.max(0, b.findIndex((q) => !q.draft)); nQ[nKey] = k; }
  return { list, i, b, k, q: b[k] };
}
const nSelOf = (q) => nSel[q.id] || (nSel[q.id] = { choice: (q.draft && q.draft.choice) || "", text: (q.draft && q.draft.text) || "" });
const nAgo = (iso) => { const s = (Date.now() - Date.parse(iso)) / 1000; return s < 60 ? "now" : s < 3600 ? `${Math.floor(s / 60)}m ago` : s < 86400 ? `${Math.floor(s / 3600)}h ago` : `${Math.floor(s / 86400)}d ago`; };
const NIMG = /\.(png|jpe?g|gif|webp|svg|avif|bmp)$/i;
// the owner, 2026-11-20: "make sure not display <svg> or raw text without render again": every text written for the
// owner (the ask's text, option details, the thread, a draft, an md file) shows as markdown with its tables, pictures
// and drawings (fb/md.js, the page's rules); each link or PC picture in it becomes a FILES entry, opened as FILES opens.
function nEntryOf(q, path, web) {
  const how = web ? "web" : NIMG.test(path) ? "picture" : NTEXT.test(path) ? "text" : "browser";
  return { how, box: q._box, cwd: q.cwd, path, pic: `${q._box}|${q.cwd}|${path}`, label: web ? path : base(path) || path };
}
const nEntry = (q, path, web) => nFull.push(nEntryOf(q, path, web)) - 1;
// the full-size view keeps its own list: a redraw of the deck under it rebuilds nFull, never this one
let nBig = [];
const nMd = (q, text, line = false) => (window.MD ? window.MD(text, (u, web) => nEntry(q, u, web), line) : esc(text || ""));
function nShot(q, path, label) {
  if (!NIMG.test(path || "")) return `<figure><div class="ph">${esc(base(path) || "no file")}</div>${label}</figure>`;
  const f = nFull.push({ pic: `${q._box}|${q.cwd}|${path}`, box: q._box, path, cwd: q.cwd, label }) - 1;
  return `<figure><img data-act="full" data-f="${f}" data-pic="${f}" alt="${label}" title="${esc(path)}">${label}</figure>`;
}
function nExample(q, e) {
  if (!e) return "";
  const note = e.note ? ` title="${esc(e.note)}"` : "";
  if (e.type === "visual") {
    const src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(e.svg || "");   // an image: nothing in it can run
    const f = nFull.push({ src, label: "drawing" }) - 1;
    return `<img class="nvis" data-act="full" data-f="${f}" src="${esc(src)}" alt="drawing"${note}>`;
  }
  if (e.type === "image") return `<div class="npair"${note}>${nShot(q, e.before, "Before")}${nShot(q, e.after, "After")}</div>`;
  if (e.type === "code") {
    const bench = (e.bench || []).map((x) => `${x.name}: ${x.before} -> ${x.after} (${x.measured ? "measured" : "estimated"})`).join("\n");
    const f = nFull.push({ text: `${e.diff || ""}\n\n${bench}`, label: "code change + benchmark" }) - 1;
    const lines = String(e.diff || "").split("\n").slice(0, 6).map((l) =>
      `<span class="${l.startsWith("+") && !l.startsWith("+++") ? "add" : l.startsWith("-") && !l.startsWith("---") ? "del" : ""}">${esc(l) || " "}</span>`).join("\n");
    return `<div class="ndraft" data-act="full" data-f="${f}"${note}>${lines}</div>`;
  }
  if (e.type === "text") {
    const f = nFull.push({ text: e.draft || "", md: true, label: "draft" }) - 1;
    return `<div class="ndraft md-draft" data-act="full" data-f="${f}"${note}>${nMd(q, e.draft || "")}</div>`;
  }
  return "";
}
// the owner's pick 2026-11-18 (Q2 "(a)"): "the inbox don't show all the files and links so I can review directly in
// hayaku". FILES lists the ask's files (as the page's Files section, Inbox.tsx) plus every path and link written in its
// text, its option details and its thread: pictures, md and text open full size here; html, pdf, video and any other
// file open in the browser from the box's ticket; web links open in the browser.
const NTEXT = /\.(md|markdown|txt|log|json|jsonl|csv|tsv|py|ts|tsx|js|mjs|go|rs|c|h|cpp|cu|css|ya?ml|toml|ini|sh|ps1|sql|xml)$/i;
const NFILE = /^[\w.\-\\/:~ ]+\.[a-z0-9]{1,8}$/i;
function nRefs(q) {
  const out = new Map();
  const add = (raw, web) => {
    const p = String(raw || "").trim().replace(/^<|>$/g, "").replace(/[.,;:]+$/, "").replace(/:\d+$/, "");
    if (!p || (!web && !NFILE.test(p))) return;
    const k = web ? p : p.replace(/\\/g, "/").toLowerCase();
    if (!out.has(k)) out.set(k, { path: p, web });
  };
  for (const f of q.files || []) add(f, false);
  const texts = [q.text, ...(q.options || []).map((o) => o.detail), ...(q.thread || []).map((x) => x.text)];
  for (const [key, got] of nReply) if (key.startsWith(`${q._box}|${q.id}|`) && typeof got === "string") texts.push(got);
  for (const t of texts) {
    const s = String(t || "");
    for (const m of s.matchAll(/\]\(\s*(<[^>\n]+>|[^)\s]+)\s*\)/g)) {
      const u = m[1].replace(/^<|>$/g, "");
      if (/^https?:\/\//i.test(u)) add(u, true);
      else if (/^file:/i.test(u)) add(u.replace(/^file:\/+/i, ""), false);
      else if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(u) && !u.startsWith("#")) add(u, false);
    }
    for (const m of s.matchAll(/https?:\/\/[^\s)<>\]"'`]+/g)) add(m[0], true);
    for (const m of s.matchAll(/`([^`\n]+)`/g)) if (/[\\/]/.test(m[1])) add(m[1], false);
    for (const m of s.matchAll(/(?:^|[\s(\["'])([A-Za-z]:[\\/][^\s`"'<>|*?()\[\]]+)/g)) add(m[1], false);
  }
  return [...out.values()];
}
function nFiles(q) {
  const refs = nRefs(q);
  if (!refs.length) return "";
  const rows = refs.map((r) => {
    const how = r.web ? "web" : NIMG.test(r.path) ? "picture" : NTEXT.test(r.path) ? "text" : "browser";
    const f = nFull.push({ how, box: q._box, cwd: q.cwd, path: r.path, pic: `${q._box}|${q.cwd}|${r.path}`, label: r.web ? r.path : base(r.path) || r.path }) - 1;
    const tag = { web: "WEB", picture: "PIC", text: "TXT", browser: "OPEN" }[how];
    return `<div class="nfile" data-act="file" data-f="${f}" title="${esc(r.path)}"><b>${tag}</b><span>${esc(r.web ? r.path : base(r.path) || r.path)}</span></div>`;
  }).join("");
  return `<div class="nfiles"><div class="nthh">FILES + LINKS (${refs.length})</div>${rows}</div>`;
}
async function nOpenFile(x) {
  if (x.how === "web") return invoke("open_web", { url: x.path });
  if (x.how === "browser") return FB.fileOpen(x.box, x.path, x.cwd);
  if (x.how === "picture") {
    if (typeof nPicSrc.get(x.pic) !== "string") nPicSrc.set(x.pic, await FB.picture(x.box, x.path, x.cwd));
    return nShowFull({ pic: x.pic, path: x.path, label: x.label });
  }
  nShowFull({ text: await FB.fileText(x.box, x.path, x.cwd), md: /\.(md|markdown)$/i.test(x.path), path: x.path, label: x.label });
}
function renderNeed() {
  if (layer !== "need") return;
  const { list, i, b, k, q } = nNow();
  const pg = `<b data-act="prev" class="${i > 0 ? "" : "off"}">‹</b>${list.length ? i + 1 : 0} / ${list.length}<b data-act="next" class="${i < list.length - 1 ? "" : "off"}">›</b>`;
  if (pg !== nPgHtml) $("npg").innerHTML = nPgHtml = pg;
  nFull = [];
  let h = "", act = "";
  if (!window.FB || !FB.signedIn()) h = `<div class="nempty">Not signed in: MENU > Sign in with Google to see what waits for you.</div>`;
  else if (!nItems) h = `<div class="nempty">${esc(nErr || "loading the asks from your boxes...")}</div>`;
  else if (!q) h = `<div class="nempty">Nothing waits for you.</div>`;
  else {
    const pk = `${q._box}|${q.planId}`, plan = q.planId ? nPlans.get(pk) : "";
    if (q.planId && plan == null) {
      nPlans.set(pk, "");
      FB.planTitle(q._box, q.planId).then((t) => { nPlans.set(pk, t || ""); renderNeed(); }, () => {});
    }
    const meta = q.kind === "question"
      ? [q.machine, plan || q.workType, q.planId ? `round ${q.round || 0}` : "", `question ${k + 1} of ${b.length}`, nAgo(q.createdAt)]
      : [q.machine, q.workType, NKIND[q.kind] || q.kind, nAgo(q.createdAt)];
    h += `<div class="nmeta">${esc(meta.filter(Boolean).join(" · "))}</div><div class="nq">${esc(q.title)}</div>`;
    if (q.kind === "approval") h += `<div class="nctx call">${esc(q.text)}</div>`;
    else if (q.text && q.text !== q.title) h += `<div class="nctx">${nMd(q, q.text)}</div>`;
    h += nFiles(q);
    if (b.length > 1) h += `<div class="ndots">${b.map((x, n) => `<i data-act="q" data-i="${n}" class="${n === k ? "now" : x.draft ? "saved" : ""}" title="question ${n + 1}${x.draft ? ": saved" : ""}"></i>`).join("")}</div>`;
    const sel = nSelOf(q), picks = sel.choice.split(", ");
    const pickable = q.kind === "question" && nOpen(q);
    if (q.kind !== "approval" && (q.options || []).length) {
      h += `<div class="ncards">` + q.options.map((o, n) => {
        const on = q.multi ? picks.includes(o.label) : sel.choice === o.label;
        return `<div class="ncard${on ? " sel" : ""}${q.multi ? " multi" : ""}${pickable ? "" : " dis"}" data-act="pick" data-i="${n}"><span class="rad"></span>`
          + `<div class="tx"><span class="l">(${String.fromCharCode(97 + n)}) ${esc(o.label)}</span>${q.recommended === n ? `<span class="rec">REC</span>` : ""}`
          + `${o.detail ? `<div class="d">${nMd(q, o.detail, true)}</div>` : ""}${o.differs ? `<div class="df">≠ ${nMd(q, o.differs, true)}</div>` : ""}</div>`
          + nExample(q, o.example) + `</div>`;
      }).join("") + `</div>`;
    }
    const dash = `<button type="button" class="o" data-act="open">OPEN ON DASHBOARD</button>`;
    if (q.kind === "approval") act = `<button type="button" data-act="allow">ALLOW</button><button type="button" class="no" data-act="deny">DENY</button>`;
    else if (q.kind === "suggestion") act = `<button type="button" data-act="accept">ACCEPT</button><button type="button" class="no" data-act="decline">DECLINE</button>`;
    else if (q.kind === "result") act = `<button type="button" data-act="reviewed">MARK REVIEWED</button>`;
    else if (b.length === 1) act = `<button type="button" data-act="answer">ANSWER</button>`;
    else {
      const open = b.filter(nOpen), ready = open.length && open.every((x) => x.draft);
      act = `<button type="button" data-act="save">${q.draft ? "CHANGE, NEXT" : "SAVE, NEXT"}</button>`
        + (ready ? `<button type="button" data-act="sendall">SEND ${open.length} ANSWERS</button>` : "");
    }
    if (pickable && q.via !== "hook") act += `<button type="button" class="ab" data-act="askback">ASK BACK</button>`;
    h += nThread(q);
    act += dash;
  }
  if (nBusy) act = act.replace(/<button /g, "<button disabled ");
  let changed = false;
  if (h !== nHtml) { const keep = nKeep(); $("nbody").innerHTML = nHtml = h; nRestore(keep); changed = true; nFill(); }
  if (act !== nActHtml) { $("nact").innerHTML = nActHtml = act; changed = true; }
  const note = $("nnote");
  if (note.hidden !== !q) { note.hidden = !q; changed = true; }
  if (q && nCur !== q.id) { nCur = q.id; note.value = nSelOf(q).text; }
  const left = b && b.length > 1 ? b.filter((x) => nOpen(x) && !x.draft).length : 0;
  const say = nSay || (b && b.length > 1 ? `${b.length - left} of ${b.length} saved · all ${b.length} go together after the last` : "");
  setText($("nsay"), say);
  const sc = nSayBad ? "nsay bad" : "nsay"; if ($("nsay").className !== sc) $("nsay").className = sc;
  const boxesN = new Set((nItems || []).map((x) => x._box)).size;
  setText($("nfoot"), `${(nItems || []).length} waiting on ${boxesN} box${boxesN === 1 ? "" : "es"} · oldest first · click a picture: full size · listens only while open`);
  if (changed && shown === "need") fit();
}
// the owner, 2026-11-18: "the needs got refresh after a while which make a long report need many scroll": a redraw
// (any inbox change on a box, a new "Xm ago") put every box back at the top. The same ask now keeps each box's scroll.
// Q1 "(a) All": details, options, files, thread and the note have a drag edge; each height is kept in this hayaku.
const NBOXES = ["nctx", "ncards", "nfiles", "nthr"];
function nKeep() {
  const b = $("nbody"), k = { id: nCur };
  for (const c of NBOXES) { const el = b.querySelector("." + c); if (el) k[c] = el.scrollTop; }
  return k;
}
function nRestore(k) {
  const b = $("nbody"), { q } = nNow(), same = !!q && k.id === q.id;
  for (const c of NBOXES) {
    const el = b.querySelector("." + c);
    if (!el) continue;
    const hgt = Number(localStorage.getItem("need.h." + c));
    if (hgt > 0) { el.style.height = hgt + "px"; el.style.maxHeight = "none"; }
    if (same && k[c]) el.scrollTop = k[c];
  }
}
function nSaveHeights() {
  for (const el of [...NBOXES.map((c) => $("nbody").querySelector("." + c)), $("nnote")]) {
    if (!el || !el.style.height) continue;
    const key = "need.h." + (el.id === "nnote" ? "nnote" : NBOXES.find((c) => el.classList.contains(c)));
    const hgt = Math.round(parseFloat(el.style.height));
    if (hgt > 0 && String(hgt) !== localStorage.getItem(key)) { localStorage.setItem(key, String(hgt)); el.style.maxHeight = "none"; }
  }
}
document.addEventListener("mouseup", () => { if (layer === "need") nSaveHeights(); });
{ const hgt = Number(localStorage.getItem("need.h.nnote")); if (hgt > 0) $("nnote").style.height = hgt + "px"; }
// the window follows the deck while a box is dragged taller or shorter
let nFitAsk = 0;
new ResizeObserver(() => { if (shown === "need" && !nFitAsk) nFitAsk = requestAnimationFrame(() => { nFitAsk = 0; fit(); }); }).observe($("nbox"));
// plan c5cb9485 s12 (preview "Approve"): the ask's thread under its options, as the page shows it (Inbox.tsx Thread):
// you asked, you saved, the session's reply, a redraw. A reply made after 2026-11-08 keeps only its length in the record:
// its words are read from the session's log on the box that holds the ask (main.rs box_text reply), shown, never stored.
const nReply = new Map();
function nThread(q) {
  const t = q.thread || [];
  if (!t.length) return "";
  let k = 0, h = "";
  for (const x of t) {
    const who = x.who === "owner" ? (x.kind === "ask" ? "you asked" : "you saved") : x.kind === "redraw" ? "session redrew" : "session";
    let body;
    if (x.kind === "answer") body = `<b>${esc(x.choice || "")}</b>${x.choice && x.text ? " · " : ""}${x.text ? nMd(q, x.text, true) : ""}`;
    else if (x.who === "session" && x.kind !== "redraw" && x.text == null) {
      const key = `${q._box}|${q.id}|${k}`, got = nReply.get(key);
      if (got === undefined && q.sessionId) {
        nReply.set(key, null);
        FB.replyText(q._box, q.sessionId, q.id, k).then((r) => nReply.set(key, (r && r.text) || ""), (e) => nReply.set(key, { err: String(e.message || e).slice(0, 80) }))
          .then(() => { if (layer === "need") renderNeed(); });
      }
      body = typeof got === "string" ? nMd(q, got) : got && got.err ? `<i>${esc(got.err)}</i>` : `<i>reading the reply from ${esc(q.machine || q._box)}...</i>`;
    } else body = nMd(q, x.text || "");
    if (x.who === "session" && x.kind !== "redraw") k += 1;
    const c = x.who === "owner" ? (x.kind === "ask" ? "ask" : "own") : x.kind === "redraw" ? "redraw" : "ses";
    h += `<div class="nth ${c}"><span>${who} · ${esc(nAgo(x.at))}</span>${body}</div>`;
  }
  return `<div class="nthr"><div class="nthh">THREAD (${t.length})</div>${h}</div>`;
}
// the page's askBack (web/src/data.ts): the owner's question as one more thread line; the session replies in the thread
async function nAskBack(q, text) {
  const thread = [...(q.thread || []), { who: "owner", kind: "ask", text, at: new Date().toISOString() }];
  await FB.needsWrite(q._box, q.id, { thread });
  q.thread = thread;   // shown at once; the next read of the box brings the same
}
// the pictures of the shown ask, from the box that asked (main.rs box_picture); kept only while the deck is open
function nFill() {
  for (const img of document.querySelectorAll("#nbody img[data-pic]")) {
    const x = nFull[Number(img.dataset.pic)];
    if (!x) continue;
    const got = nPicSrc.get(x.pic);
    if (typeof got === "string") { if (img.src !== got) img.src = got; continue; }
    if (got && got.err) { img.replaceWith(Object.assign(document.createElement("div"), { className: "ph", textContent: `${base(x.path)}: ${got.err}` })); continue; }
    if (got) continue;   // asked already
    nPicSrc.set(x.pic, { asking: true });
    FB.picture(x.box, x.path, x.cwd).then((src) => nPicSrc.set(x.pic, src), (e) => nPicSrc.set(x.pic, { err: String(e.message || e).slice(0, 60) }))
      .then(() => { if (layer === "need") nFill(); });
  }
}
function nShowFull(x) {
  const el = $("nfull");
  if (!x) { if (!el.hidden) { el.hidden = true; el.replaceChildren(); } return; }
  el.replaceChildren();
  if (x.text != null && x.md && window.MD) {
    // an md file or a draft: shown rendered (fb/md.js gives safe HTML); its links and pictures open from FILES
    const q = nNow().q, box = document.createElement("div");
    box.className = "nfull-md";
    box.dataset.act = "stay";   // reading or selecting the text never closes the view
    nBig = [];
    box.innerHTML = window.MD(x.text, (u, web) => (q ? nBig.push(nEntryOf(q, u, web)) - 1 : null))
      .replace(/data-act="file"/g, 'data-act="bigfile"').replace(/data-act="full"/g, 'data-act="bigpic"');
    el.append(box);
    for (const img of box.querySelectorAll("img[data-pic]")) {
      const y = nBig[Number(img.dataset.pic)];
      if (y) FB.picture(y.box, y.path, y.cwd).then((src) => { img.src = src; }, (e) => { img.alt = `${y.label}: ${String(e.message || e).slice(0, 60)}`; });
    }
  } else if (x.text != null) el.append(Object.assign(document.createElement("pre"), { textContent: x.text }));
  else {
    const src = x.src || nPicSrc.get(x.pic);
    if (typeof src !== "string") return;
    el.append(Object.assign(document.createElement("img"), { src, alt: x.label }));
  }
  el.append(Object.assign(document.createElement("span"), { textContent: `${x.label}${x.path ? " · " + x.path : ""} · click to close` }));
  el.dataset.act = "close"; el.hidden = false;
}
// the page's own writes (web/src/data.ts): answerItem, saveDraft, sendBatch, on the box that holds the ask
const nAnswer = (q, choice, text) => FB.needsWrite(q._box, q.id, { status: "answered", answer: { choice, text, at: new Date().toISOString() }, error: null });
async function nDraft(q, choice, text) {
  const at = new Date().toISOString(), draft = { choice, text, at };
  const thread = [...(q.thread || []), { who: "owner", kind: "answer", choice, text, at }];
  await FB.needsWrite(q._box, q.id, { draft, thread });
  q.draft = draft; q.thread = thread;   // shown at once; the next read of the box brings the same
}
async function nRun(f) {
  nBusy = true; nSay = "sending..."; nSayBad = false; renderNeed();
  try { await f(); nSay = ""; } catch (e) { nSay = "not sent: " + String(e.message || e).slice(0, 80); nSayBad = true; }
  nBusy = false; renderNeed();
}
function needAct(el) {
  const a = el.dataset.act, { list, i, b, k, q } = nNow();
  if (a === "close") return nShowFull(null);
  if (a === "stay") return;
  if (a === "bigpic" || a === "bigfile") {   // a picture or a link inside the full-size md view
    const y = nBig[Number(el.dataset.f)];
    if (!y) return;
    return void nOpenFile(y).catch((e) => { nSay = `${y.label}: ${String(e && e.message || e).slice(0, 90)}`; nSayBad = true; renderNeed(); });
  }
  if (a === "full") return nShowFull(nFull[Number(el.dataset.f)]);
  if (a === "file") {
    const x = nFull[Number(el.dataset.f)];
    if (!x) return;
    nSay = `opening ${x.label}...`; nSayBad = false; setText($("nsay"), nSay);
    return void nOpenFile(x).then(() => { nSay = x.how === "web" || x.how === "browser" ? `${x.label}: opened in the browser` : ""; renderNeed(); },
      (e) => { nSay = `${x.label}: ${String(e && e.message || e).slice(0, 90)}`; nSayBad = true; renderNeed(); });
  }
  if (a === "prev" || a === "next") { const j = i + (a === "next" ? 1 : -1); if (list[j]) { nKey = nKeyOf(list[j]); nSay = ""; nShowFull(null); renderNeed(); } return; }
  if (!q || nBusy) return;
  if (a === "open") return void invoke("open_item", { id: q.id }).catch(() => {});
  if (a === "q") { nQ[nKey] = Number(el.dataset.i); nSay = ""; return renderNeed(); }
  const sel = nSelOf(q), text = sel.text.trim();
  if (a === "pick") {
    if (q.kind !== "question" || !nOpen(q)) return;
    const o = q.options[Number(el.dataset.i)].label;
    if (q.multi) {
      const now = sel.choice.split(", ").filter(Boolean), next = now.includes(o) ? now.filter((l) => l !== o) : [...now, o];
      sel.choice = q.options.map((x) => x.label).filter((l) => next.includes(l)).join(", ");   // in the offered order, as the page joins it
    } else sel.choice = sel.choice === o ? "" : o;
    nSay = ""; nSayBad = false; return renderNeed();
  }
  if (a === "askback") {
    if (q.kind !== "question" || !nOpen(q)) return;
    if (!text) { nSay = "Write your question in the note first."; nSayBad = true; return renderNeed(); }
    return nRun(async () => { await nAskBack(q, text); sel.text = ""; $("nnote").value = ""; })
      .then(() => { if (!nSayBad) { nSay = "asked · the session replies in the thread"; renderNeed(); } });
  }
  if (a === "allow" || a === "deny") return nRun(() => nAnswer(q, a === "allow" ? "Allow" : "Deny", text));
  if (a === "accept" || a === "decline") return nRun(() => nAnswer(q, a === "accept" ? "Accept" : "Decline", text));
  if (a === "reviewed") return nRun(() => nAnswer(q, text ? "Reviewed, see note" : "", text));
  if (a === "answer" || a === "save") {
    if (!sel.choice && !text) { nSay = "Pick an option or write an answer first."; nSayBad = true; return renderNeed(); }
    if (a === "answer") return nRun(async () => { await nDraft(q, sel.choice, text); await nAnswer(q, sel.choice, text); });
    return nRun(async () => {
      await nDraft(q, sel.choice, text);
      const n = b.findIndex((x, j) => j > k && nOpen(x) && !x.draft), m = b.findIndex((x) => nOpen(x) && !x.draft);
      nQ[nKey] = n >= 0 ? n : m >= 0 ? m : k;   // the next question still to answer; the last one stays for Send
    });
  }
  if (a === "sendall") {
    const open = b.filter(nOpen);
    if (open.some((x) => !x.draft)) { nSay = "Save an answer for every question first."; nSayBad = true; return renderNeed(); }
    return nRun(async () => { for (const x of open) await nAnswer(x, x.draft.choice, x.draft.text); });
  }
}
$("nnote").addEventListener("input", (e) => { const { q } = nNow(); if (q) nSelOf(q).text = e.target.value; nSay = ""; nSayBad = false; setText($("nsay"), ""); });
// The notification bubble (the owner, 2026-11-30: "I want hayaku can have the notification bubble like when turn on
// notification on ios too"; picks: "A: iOS banner beside hayaku", "Same as iOS", "Stays for all" with "also need a next
// and back to iterate through the list of noti and can read full text with scroll feature", "In hayaku when it can").
// The records come from each box (fb/entry.js); what was there before hayaku first ran is taken as seen. The ids still
// open and the ids seen are kept, so a restart shows the open ones again; the words are never stored here.
const ntRead = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (_) { return d; } };
const ntGrip = $("ntgrip"), NTMIN = { w: 220, h: 110 };
let ntSize = ntRead("notice.size", null), ntDrag = null, ntOver = true;   // ntSize null: never resized, 320 px and up to 150 px of text
let ntList = [], ntAt = 0, ntSide = "right", ntHover = false, ntDrawn = null;
const ntFull = new Map();                          // notice id -> its full text, read when shown
const ntSeen = ntRead("notice.seen", {});          // box -> the ids of its newest records
const ntPend = new Set(ntRead("notice.open", [])); // open before a restart, their box not heard yet
function noticeSave() {
  localStorage.setItem("notice.seen", JSON.stringify(ntSeen));
  localStorage.setItem("notice.open", JSON.stringify([...ntList.filter((n) => !n.local).map((n) => n.id), ...ntPend]));
}
function noticeGot(box, docs) {
  const first = !ntSeen[box], seen = new Set(ntSeen[box] || []), here = new Set(ntList.map((n) => n.id));
  const add = docs.filter((n) => !here.has(n.id) && (ntPend.has(n.id) || (!first && !seen.has(n.id))));
  ntSeen[box] = docs.map((n) => n.id);             // a record that left the newest 50 is never sent again
  for (const n of add) ntPend.delete(n.id);
  const cur = ntList[ntAt];
  ntList = [...ntList, ...add].sort((a, b) => String(b.at).localeCompare(String(a.at)));
  noticeSave();
  if (!add.length) return;
  // the newest shows first, as on iOS; the one being read (pointer on it, or scrolled) stays
  ntAt = cur && (ntHover || $("nttext").scrollTop > 0) ? Math.max(0, ntList.findIndex((n) => n.id === cur.id)) : 0;
  noticeShow();
}
function noticeClear() { ntList = []; ntAt = 0; ntFull.clear(); ntPend.clear(); noticeSave(); noticeShow(); }
const noticeLink = (n) => { const m = /^\/\?(item|run|plan)=([A-Za-z0-9]{1,40})$/.exec(n.url || ""); return m ? { kind: m[1], id: m[2] } : null; };
function noticeShow() {
  const n = ntList[ntAt];
  $("ntc").hidden = !n;
  if (!n) { ntDrawn = null; ntHover = false; fit(); return; }
  const text = ntFull.get(n.id) || n.text || "";
  setText($("nttitle"), n.title || ""); setText($("ntwhen"), nAgo(n.at));
  setText($("ntnum"), `${ntAt + 1} of ${ntList.length}`);
  $("ntback").disabled = ntAt === 0; $("ntnext").disabled = ntAt >= ntList.length - 1;
  $("ntall").hidden = ntList.length < 2;           // one notice: its x closes it
  if (ntDrawn !== n.id + text) {                   // the scroll stays when the same notice gets its full text
    const at = ntDrawn && ntDrawn.startsWith(n.id) ? $("nttext").scrollTop : 0;
    $("nttext").innerHTML = window.MD ? window.MD(text, () => null) : esc(text);
    $("nttext").scrollTop = at;
    ntDrawn = n.id + text;
  }
  fit();
  if (!ntFull.has(n.id)) noticeRead(n);
}
// the full text: a push of an ask carries its first line only, a push of an ended run its reply's first line
async function noticeRead(n) {
  const l = noticeLink(n);
  ntFull.set(n.id, n.text || "");
  try {
    let t = "";
    if (l && l.kind === "item") t = ((await FB.oneDoc(n._box, `inbox/${l.id}`)) || {}).text;
    else if (l && l.kind === "run" && /^(Run|Message) done/.test(n.title)) t = ((await FB.runText(n._box, l.id, false)) || {}).text;
    if (t && t.length > (n.text || "").length && ntList.includes(n)) { ntFull.set(n.id, t); if (ntList[ntAt] === n) noticeShow(); }
  } catch (_) {}   // the box does not answer: the notice's own text stays
}
function noticeDrop(n) {
  const i = ntList.indexOf(n);
  if (i < 0) return;
  ntList.splice(i, 1); ntFull.delete(n.id);
  if (ntAt > i || ntAt >= ntList.length) ntAt = Math.max(0, ntAt - 1);
  noticeSave(); noticeShow();
  if (n.local) alStop(n.alarmId, true);   // an alarm's notice closed (x or a click): the alarm stops
}
// the owner, 2026-12-01: "hayaku noti bubble need a close all button": every notice in the list goes; one of a box not
// heard yet was never counted, so it still shows when its box answers
function noticeCloseAll() { const loc = ntList.filter((n) => n.local); ntList = []; ntAt = 0; ntFull.clear(); noticeSave(); noticeShow(); for (const n of loc) alStop(n.alarmId, true); }
async function noticeClick(t) {
  const n = ntList[ntAt];
  if (!n) return;
  if (t.closest("#ntx")) return noticeDrop(n);
  if (t.closest("#ntall")) return noticeCloseAll();
  if (t.closest("#ntback")) { if (ntAt > 0) { ntAt -= 1; noticeShow(); } return; }
  if (t.closest("#ntnext")) { if (ntAt < ntList.length - 1) { ntAt += 1; noticeShow(); } return; }
  if (t.closest(".ntnav")) return;                 // beside an arrow
  const l = noticeLink(n);
  if (!l) return noticeDrop(n);
  let opened = false;
  if (l.kind === "item") {                         // still waiting: in the NEEDS YOU deck; else its page
    const d = await FB.oneDoc(n._box, `inbox/${l.id}`).catch(() => null);
    if (d && d.status === "open") {
      nGo = l.id; opened = true;
      if (layer === "need") { needGoto(); renderNeed(); } else await go("need");
    }
  }
  if (!opened) await invoke({ item: "open_item", run: "open_run", plan: "open_plan" }[l.kind], { id: l.id }).catch(() => {});
  noticeDrop(n);
}
$("ntc").addEventListener("mouseenter", () => { ntHover = true; });
$("ntc").addEventListener("mouseleave", () => { ntHover = false; });
setInterval(() => { const n = ntList[ntAt]; if (n) setText($("ntwhen"), nAgo(n.at)); }, 30000);
// where the bubble sits, in CSS px around the badge: beside the ring while closed (the side with room on this screen),
// over the open layer otherwise (under it when the screen ends there)
async function noticeRect(state, rs) {
  if ($("ntc").hidden) return null;
  const k = (zoom || 1) * (window.devicePixelRatio || 1);
  let at = null, scr = null, w = ntSize ? ntSize.w : 320;
  try {
    const p = await win.outerPosition(), m = await T.window.currentMonitor();
    if (m && badgePx) { at = [p.x + badgePx[0], p.y + badgePx[1]]; scr = [m.position.x, m.position.y, m.position.x + m.size.width, m.position.y + m.size.height]; }
  } catch (_) {}
  const el = $("ntc"), closed = state === "closed";
  // no wider or taller than the screen has room for; a resize under way keeps its side
  if (closed && at) {
    const right = (scr[2] - at[0]) / k - 56, left = (at[0] - scr[0]) / k - 56;
    if (!ntDrag) ntSide = w <= right ? "right" : w <= left || left > right ? "left" : "right";
    w = Math.min(w, Math.max(NTMIN.w, Math.floor(ntSide === "left" ? left : right)));
  }
  if (at) w = Math.min(w, Math.floor((scr[2] - scr[0]) / k) - 8);
  el.classList.toggle("sized", !!ntSize);
  el.style.width = `${w}px`;
  el.style.height = ntSize ? `${at ? Math.min(ntSize.h, Math.floor((scr[3] - scr[1]) / k) - 8) : ntSize.h}px` : "";
  const h = el.offsetHeight || 90;
  ntGrip.className = "ntgrip" + (closed && ntSide === "left" ? " l" : "") + (!closed && ntOver ? " t" : "");
  if (closed) {
    const x = ntSide === "left" ? -52 - w : 52;
    let y = ntSize ? ntSize.top : -h / 2;
    if (at) y = Math.max(Math.min(y, (scr[3] - at[1]) / k - h - 4), (scr[1] - at[1]) / k + 4);
    y = Math.round(y);   // half pixels would let the ring creep
    return [x, y, x + w, y + h];
  }
  const top = Math.min(...rs.map((r) => r[1])), bottom = Math.max(...rs.map((r) => r[3]));
  if (!ntDrag) ntOver = !(at && at[1] + (top - 10 - h) * k < scr[1]);
  ntGrip.className = "ntgrip" + (ntOver ? " t" : "");
  const y = ntOver ? top - 10 - h : bottom + 10;
  return [-38, y, -38 + w, y + h];
}
// the owner, 2026-11-30: "I want the noti bubble can be resize and the view port can grow bigger or smaller as responsive
// to the size": the corner away from the ring resizes it, the text fills what the size leaves; kept in this hayaku.
// top: where its top sits from the ring's centre (it stays there while the corner moves)
let ntFitting = false;
ntGrip.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  e.stopPropagation(); e.preventDefault();
  ntGrip.setPointerCapture(e.pointerId);
  const el = $("ntc"), closed = shown === "closed";
  ntDrag = { x: e.screenX, y: e.screenY, w: el.offsetWidth, h: el.offsetHeight,
    top: closed && badgeAt ? Math.round(parseFloat(el.style.top) - badgeAt[1]) : ntSize ? ntSize.top : null,
    sx: closed && ntSide === "left" ? -1 : 1, sy: !closed && ntOver ? -1 : 1 };
});
ntGrip.addEventListener("pointermove", (e) => {
  if (!ntDrag) return;
  const z = zoom || 1, d = ntDrag;
  const w = Math.max(NTMIN.w, Math.round(d.w + d.sx * (e.screenX - d.x) / z)), h = Math.max(NTMIN.h, Math.round(d.h + d.sy * (e.screenY - d.y) / z));
  ntSize = { w, h, top: d.top == null ? -Math.round(h / 2) : d.top };
  if (ntFitting) return;   // one redraw at a time: the last size is always drawn at the end
  ntFitting = true;
  requestAnimationFrame(() => fit().finally(() => { ntFitting = false; }));
});
const ntGripEnd = (e) => {
  if (!ntDrag) return;
  try { ntGrip.releasePointerCapture(e.pointerId); } catch (_) {}
  if (ntSize) {   // what the screen let it be, not what the pointer asked for
    fit().then(() => {
      const el = $("ntc");
      if (!el.hidden) ntSize = { ...ntSize, w: el.offsetWidth, h: el.offsetHeight };
      localStorage.setItem("notice.size", JSON.stringify(ntSize)); ntDrag = null; fit();
    });
  } else ntDrag = null;
};
ntGrip.addEventListener("pointerup", ntGripEnd);
ntGrip.addEventListener("pointercancel", ntGripEnd);
// dragged: the bubble changes side when this one has no room any more
let ntMove = 0;
T.event.listen("tauri://move", () => {
  if ($("ntc").hidden || shown !== "closed") return;
  clearTimeout(ntMove);
  ntMove = setTimeout(async () => { const was = ntSide; await fitLine; await noticeRect("closed", []); if (ntSide !== was && shown === "closed") fit(); }, 500);
});
let nGo = null;   // the ask a notice opened: the deck goes to it once
function needGoto() {
  const b = nGo && nAsks().find((x) => x.some((q) => q.id === nGo));
  if (b) { nKey = nKeyOf(b); nQ[nKey] = b.findIndex((q) => q.id === nGo); nGo = null; }
}
function needOn() {
  nItems = null; nErr = ""; nHtml = nActHtml = nPgHtml = null; nCur = null;
  if (window.FB && FB.signedIn()) FB.needsOpen((items) => { nItems = items; nErr = ""; needGoto(); renderNeed(); }, (e) => { nErr = String(e); if (!nItems) renderNeed(); });
  renderNeed();
}
function needOff() { if (window.FB) FB.needsClose(); nItems = null; nPicSrc.clear(); nPlans.clear(); nShowFull(null); }

// (d) the hotkey composer (plan c5cb9485 s5). The owner's pick (round 2): "Set in menu": right click > Hotkey opens
// this box; the keys pressed here are set at once (hotkey.rs registers them first, so a combo another app or the
// system holds is refused and the old key stays). The key, pressed with any app in front, opens node 3 here.
let keyOld = "";
const KMOD = ["Control", "Shift", "Alt", "Meta", "AltGraph", "OS"];
function keyName(e) {
  // the key's place on the keyboard (e.code); a key with no place (some remote or injected input) by its name
  const c = e.code || (e.key === " " ? "Space" : e.key && e.key.length === 1 ? (/[a-z]/i.test(e.key) ? "Key" + e.key.toUpperCase() : /\d/.test(e.key) ? "Digit" + e.key : "") : e.key || "");
  const k = /^Key[A-Z]$/.test(c) ? c.slice(3) : /^Digit\d$/.test(c) ? c.slice(5) : c;
  return [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Super", k].filter(Boolean).join("+");
}
function keyShow(cap, cls, say, scls) {
  setText($("kcap"), cap); $("kcap").className = "kcap" + (cls ? " " + cls : "");
  setText($("ksay"), say); $("ksay").className = "ksay" + (scls ? " " + scls : "");
}
async function keySet(combo) {
  try {
    const got = await invoke("hotkey_set", { combo });
    keyOld = got; keyErr = ""; setText($("know"), got || "none");
    keyShow(got || "cleared", "ok", got ? `set: press ${got} with any app in front to open SEND` : "no key now", "ok");
  } catch (e) { keyShow(combo, "bad", String(e), "bad"); }
}
T.event.listen("hotkey-capture", (e) => {
  keyOld = String(e.payload || ""); setText($("know"), keyOld || "none");
  keyShow("press the keys...", "", "Ctrl, Alt, Shift or Win + a key · Esc closes");
  go("key"); window.focus();
});
window.addEventListener("keydown", (e) => {
  if (layer !== "key") return;
  e.preventDefault();
  if (e.key === "Escape") return void go("menu");
  if (KMOD.includes(e.key)) { keyShow(keyName(e) + "+...", "", "now the key"); return; }
  const combo = keyName(e);
  keyDown.add(e.code);
  if (!(e.ctrlKey || e.altKey || e.shiftKey || e.metaKey)) return keyShow(combo, "bad", "add Ctrl, Alt, Shift or Win to the key", "bad");
  keyShow(combo, "", "setting...");
  keySet(combo);
});
T.event.listen("hotkey", () => {
  if (layer !== "send") go("send");
  setTimeout(() => $("smsg").focus(), 400);   // type at once
  voiceOn();                                   // s6: "Hotkey = SEND + mic on"
});
T.event.listen("hotkey-error", (e) => { keyErr = String(e.payload); rowsHtml = null; show(); });
// a combo another app holds never reaches this window as a key press (the system hands it to that app), only its
// release does: a key let go that was never seen going down is a taken combo
const keyDown = new Set();
window.addEventListener("keyup", (e) => {
  if (layer !== "key" || KMOD.includes(e.key)) return;
  if (keyDown.delete(e.code)) return;
  keyShow(keyName(e), "bad", `${keyName(e)} is taken by another app or the system: pick another`, "bad");
});

// (b) the voice toggle, English (plan c5cb9485 s6). The owner's words (2026-11-14): "no need to hold, use toggle just
// click and mic on to use speech to text until I click send"; pick "Hotkey = SEND + mic on". The s5 key or the MIC
// button turns the mic on (voice.rs); each piece of speech, cut at a pause, is written into the message as text. Send
// turns the mic off, waits for the last piece, then sends; Esc or closing the box turns it off and drops the rest.
let vOn = false, vEngine = "", vSrc = "", vAt = 0, vTick = null, vErr = "";
function voiceLine() {
  const el = $("svoice");
  const t = vOn ? `● MIC ON · ${vEngine || "starting"} · ${mmss((Date.now() - vAt) / 1000)} · Send, Esc or close turns it off` : vErr;
  setText(el, t); el.className = vErr && !vOn ? "svoice bad" : "svoice";
  if (el.hidden !== !t) { el.hidden = !t; if (shown === "send") fit(); }
  $("smic").classList.toggle("on", vOn); setText($("smic"), vOn ? "● MIC" : "MIC");
}
async function voiceOn() {
  if (vOn) return;
  vErr = ""; vOn = true; vEngine = ""; vAt = Date.now(); voiceLine();
  try { vSrc = await invoke("voice_start"); }
  catch (e) { vOn = false; vErr = "mic: " + String(e); voiceLine(); return; }
  clearInterval(vTick); vTick = setInterval(voiceLine, 1000);
}
async function voiceOff(flush) {
  if (!vOn) return;
  if (!flush) vOn = false;   // Esc / close: text still on its way is dropped
  clearInterval(vTick); vTick = null; voiceLine();
  try { await invoke("voice_stop", { flush }); } catch (_) {}
  vOn = false; voiceLine();
}
async function sendVoice() {
  if (vOn) { setText($("snote"), "last words..."); await voiceOff(true); }
  send();
}
T.event.listen("voice-state", (e) => { const p = e.payload || {}; if (p.on) { vEngine = p.engine + (p.why ? ` (${p.why})` : ""); voiceLine(); } });
T.event.listen("voice-text", (e) => {
  const p = e.payload || {};
  if (!vOn) return;
  if (p.error) { vErr = `voice: ${p.error}`; return; }
  if (!p.text) return;
  const m = $("smsg");
  m.value = (m.value && !/\s$/.test(m.value) ? m.value + " " : m.value) + p.text;
  sNote = ""; sendReady();
});
window.addEventListener("keydown", (e) => { if (e.key === "Escape" && layer === "send" && vOn) { e.preventDefault(); voiceOff(false); } });

// Button 5: the CONFIG box (plan c5cb9485 s10). The owner's words (2026-11-14): "another step to create config node that
// do configuration inside the avatar so I can add the keys to bridge to add to its .env"; preview pick "A: 5th node
// below". Pick a box; its allowed keys show with the value masked (the last 4 only, bridge dataapi env_keys); a key
// pasted here goes to that box's bridge (env_set), which backs up its .env and writes the one line. The key lives in
// this page only while it is typed: the field is cleared on SAVE, on close and on a box change, and nothing keeps it.
// s11 (plan c5cb9485, the owner's words, 2026-11-16: "the config need to send more keys (example as the gemini model
// and everything can config in .env) so that user can put up the configuration via avatar"; pick "All keys, risky ones
// confirm"; approved preview prev-a-list / prev-a-confirm): the box lists every key the bridge reads (dataapi ENV_SPEC)
// in groups; click a row to edit it below. A secret shows its last 4 only and its field hides what is typed; a plain
// value shows in full. WORK_ROOTS, SITE_ORIGINS and OWNER_EMAIL go out only after a second CONFIRM that shows old -> new.
let cBox = localStorage.getItem("cfgBox") || "", cKeys = null, cErr = "", cSay = "", cSayCls = "", cBusy = false, cTick = null;
let cSel = "GEMINI_API_KEY", cConf = null;   // the picked key; the value waiting for CONFIRM
// the same checks as the bridge (dataapi ENV_KINDS), so a bad value is refused here with why; the bridge checks again
const HOST = "[A-Za-z0-9.\\-]{1,200}(?::\\d{1,5})?", ROOT = "[^;=\\r\\n\"'#]{1,300}=[^;=\\r\\n\"'#]{1,300}", HOSTS = "[A-Za-z0-9 _\\-]{1,40}=" + HOST;
const CFG_KINDS = {
  secret: "[A-Za-z0-9_\\-.]{8,200}", model: "[A-Za-z0-9][A-Za-z0-9_\\-.:/]{1,99}",
  url: "https?://" + HOST + "(?:/[A-Za-z0-9._~\\-/]*)?", int: "[1-9]\\d{0,6}", port: "[1-9]\\d{0,4}",
  duration: "-1|0|\\d{1,6}(?:ms|s|m|h)", hosts: HOSTS + "(?:;" + HOSTS + ")*", name: "[A-Za-z0-9][A-Za-z0-9 _.\\-]{0,59}",
  roots: ROOT + "(?:;" + ROOT + ")*", origins: "https?://" + HOST + "(?:;https?://" + HOST + ")*",
  email: "[A-Za-z0-9._%+\\-]{1,64}@[A-Za-z0-9.\\-]{1,190}\\.[A-Za-z]{2,24}", id: "[A-Za-z0-9_\\-.:]{1,200}",
};
const CFG_WHEN = { now: "used at once", restart: "used after a bridge restart", rebuild: "used after a page rebuild" };
const cfgKey = () => (cKeys || []).find((k) => k.name === cSel);
function cfgBad(k, v) {
  if (!v) return "";
  if (!new RegExp(`^(?:${CFG_KINDS[k.kind]})$`).test(v) || (k.kind === "port" && +v > 65535)) return `${k.name}: ${k.hint}`;
  return "";
}
function cfgPick(bs) {   // the last picked box, else the first online one
  if (!bs.some((b) => b.name === cBox) && bs.length) { cBox = (bs.find((b) => b.online) || bs[0]).name; localStorage.setItem("cfgBox", cBox); }
}
function cfgShown(k) {   // what a row shows: a secret's last 4, a plain value in full
  if (!k.set) return `<span class="no">not set</span>`;
  return k.secret ? `<span class="yes">set ····${esc(k.last4)}</span>` : `<span class="v" title="${esc(k.value)}">${esc(k.value)}</span>`;
}
function cfgRows() {
  if (cErr) return `<div class="ckey"><span class="no">${esc(cErr)}</span></div>`;
  if (!cKeys) return `<div class="ckey"><span class="k">reading...</span></div>`;
  let h = "", g = "";
  for (const k of cKeys) {
    if (k.group !== g) {
      g = k.group;
      h += `<div class="cgrp">${esc(g)}${g === "ACCESS" ? "  ⚠ confirm" : g === "FIREBASE" ? "  (after a page rebuild)" : ""}</div>`;
    }
    h += `<div class="ckey${k.name === cSel ? " on" : ""}${k.risky ? " risky" : ""}" data-k="${esc(k.name)}"><span class="n">${esc(k.name)}${k.risky ? " ⚠" : ""}</span>${cfgShown(k)}</div>`;
  }
  return h;
}
function cfgRender() {
  if (layer !== "config") return;
  const bs = sendBoxes();
  cfgPick(bs);
  setOpts($("cbx"), bs.length ? bs.map((b) => opt(b.name, `${b.name} (${b.online ? "online" : "offline"})`, b.name === cBox)).join("")
    : opt("", !signed ? "not signed in" : machines === null ? "loading boxes..." : "no box yet", true));
  const rows = cfgRows();
  if ($("ckeys").innerHTML !== rows) $("ckeys").innerHTML = rows;
  const k = cfgKey();
  setText($("chead"), `EDIT ${cSel}`);
  const typ = k && !k.secret ? "text" : "password";
  if ($("cval").type !== typ) $("cval").type = typ;
  const ph = !k ? "pick a key above" : k.secret ? "paste the key..." : k.hint;
  if ($("cval").placeholder !== ph) $("cval").placeholder = ph;
  const v = $("cval").value.trim();
  const bad = k ? cfgBad(k, v) : "";
  const why = cBusy ? "saving..." : !cBox ? "pick a box" : !k ? "pick a key" : bad;
  $("csave").disabled = !!why || !v || !!cErr || !cKeys || !!cConf || (k && !k.secret && k.value === v);
  $("cconf").hidden = !cConf;
  if (cConf) $("cctext").innerHTML = `Change ${esc(cConf.name)} on ${esc(cBox)}?<br><span class="o">old:</span> ${esc(cConf.old || "(not set)")}<br><span class="w">new:</span> ${esc(cConf.value)}`;
  const base = !k ? "" : k.secret
    ? `Goes into ${cBox || "the box"}'s .env only (old .env backed up first). Never stored here, never shown again: last 4 only. ${CFG_WHEN[k.when]}.`
    : `${k.hint}. Goes into ${cBox || "the box"}'s .env (old .env backed up first); ${CFG_WHEN[k.when]}.`;
  setText($("cnote"), cSay || why || base); $("cnote").className = "cnote" + (cSay ? " " + cSayCls : why && v ? " bad" : "");
  setText($("cclock"), hhmmss(new Date()));
}
function cfgSelect(name) {   // a plain key's field starts with its value; a secret's starts empty
  cSel = name; cConf = null; cSay = "";
  const k = cfgKey();
  $("cval").value = k && !k.secret ? k.value : "";
  cfgRender();
  const row = $("ckeys").querySelector(".ckey.on"); if (row) row.scrollIntoView({ block: "nearest" });
}
async function cfgLoad() {
  cfgPick(sendBoxes());
  const name = cBox; cKeys = null; cErr = ""; cConf = null; cfgRender();
  try {
    if (!window.FB || !FB.signedIn()) throw new Error("not signed in: MENU > Sign in with Google");
    const keys = await FB.envKeys(name);
    if (name === cBox) cKeys = keys;
  } catch (e) { if (name === cBox) cErr = String(e.message || e).slice(0, 80); }
  const k = cfgKey(); if (k && !k.secret && !$("cval").value) $("cval").value = k.value;
  cfgRender(); if (shown === "config") fit();
}
async function cfgSend(k, v, confirm) {
  cBusy = true; cSay = ""; cfgRender();
  try {
    const r = await FB.envSet(cBox, k.name, v, confirm);
    $("cval").value = ""; cConf = null;
    cSay = `saved ${hhmmss(new Date()).slice(0, 5)} · ${r.name} ${r.last4 !== undefined ? "····" + r.last4 : r.value}${r.backup ? " · backup " + r.backup : ""} · ${CFG_WHEN[k.when]}`; cSayCls = "ok";
    cBusy = false; await cfgLoad();
  } catch (e) { cSay = "not saved: " + String(e.message || e).slice(0, 80); cSayCls = "bad"; cBusy = false; cConf = null; cfgRender(); }
}
function cfgSave() {   // a risky key opens the CONFIRM box first; nothing is sent until CONFIRM
  const k = cfgKey(), v = $("cval").value.trim();
  if (!k || cBusy || cConf || !v || cfgBad(k, v)) return;
  if (k.risky) { cConf = { name: k.name, old: k.value, value: v }; cfgRender(); fit(); return; }
  cfgSend(k, v, false);
}
function cfgOn() { cSay = ""; cConf = null; cfgLoad(); suAuto(); cTick = setInterval(() => setText($("cclock"), hhmmss(new Date())), 1000); }
function cfgOff() { if (RM && RM.view !== "gone") { RM = null; $("cbox").classList.remove("remove"); $("cremove").hidden = true; } if (SU && SU.view !== "run") { SU = null; suRender(); } clearInterval(cTick); cTick = null; $("cval").value = ""; cKeys = null; cSay = ""; cConf = null; }
$("cbx").addEventListener("change", (e) => { cBox = e.target.value; localStorage.setItem("cfgBox", cBox); $("cval").value = ""; cSay = ""; cfgLoad(); });
$("ckeys").addEventListener("click", (e) => { const r = e.target.closest(".ckey[data-k]"); if (r && !cBusy) cfgSelect(r.dataset.k); });
$("cval").addEventListener("input", () => { cSay = ""; cfgRender(); });
$("cval").addEventListener("keydown", (e) => { if (e.key === "Enter") cfgSave(); });
$("cyes").addEventListener("click", () => { const k = cfgKey(); if (k && cConf && !cBusy) cfgSend(k, cConf.value, true); });
$("cno").addEventListener("click", () => { cConf = null; cSay = "not saved: cancelled"; cSayCls = "bad"; cfgRender(); fit(); });

// plan c5cb9485 s14: SET UP BRIDGE (the owner's words 2026-11-16: "I want to add the bridge install inside hayaku setting
// node, make it as I come to windows, linux, mac still can setup the bridge up, the other setting can show interactive
// panel to ask for the configuration or start login?"; preview "Approve", Linux "both ways", repo missing "CLONE button").
// ASK each value (checked here and again in Rust) -> REVIEW the exact setup-box command -> RUN or DRY RUN with its 8 steps
// live and START LOGIN -> DONE. Opens by itself when this box has no bridge. Reads nothing while CONFIG is closed.
const SSTEPS = ["1. Python", "2. The bridge's packages", "3. .env", "4. Sign in", "5. The local database", "6. The inbox in Claude Code", "7. The background task", "8. Registered?"];
let SU = null;   // {view, probe, v: values, repo, note, cmd, steps, cur, log, login, code, busy, dry}
const suPosix = () => SU.v.target === "ssh" || (SU.probe && SU.probe.os !== "windows");
const suOkDir = (d) => (suPosix() ? /^\/[^"'`$;&|<>*?%!]*$/ : /^[A-Za-z]:[\\/][^"'`$;&|<>*?%!]*$/).test(d) && !d.includes("..");
function suBad(k) {   // the same checks as setup.rs, said in words
  const v = SU.v[k].trim();
  if (k === "host") return SU.v.target !== "ssh" ? "" : /^[A-Za-z0-9._@-]{1,80}$/.test(v) && !v.startsWith("-") ? "" : "host or user@host";
  if (k === "name") return /^[A-Za-z0-9_-]{1,40}$/.test(v) ? "" : "1 to 40 letters, digits, - or _";
  if (k === "url") return /^https:\/\/[A-Za-z0-9.:\/_-]+$/.test(v) ? "" : "must start with https://";
  if (k === "port") return /^\d+$/.test(v) && +v >= 1024 && +v <= 65535 ? "" : "1024 to 65535";
  if (k === "roots") return v && v.split(";").every((p) => { const [n, ...r] = p.split("="); return /^[A-Za-z0-9_-]{1,40}$/.test(n) && suOkDir(r.join("=").trim()); }) ? "" : "name=absolute folder, ; between them";
  if (k === "dir") return suOkDir(v) ? "" : "an absolute folder path";
  return "";
}
const suHost = () => (SU.v.target === "ssh" ? SU.v.host.trim() : null);
async function suProbe() {
  SU.probe = await invoke("setup_probe").catch(() => ({ os: "windows", bridge: false }));
  const sep = SU.probe.os === "windows" ? "\\" : "/";
  if (!SU.v.dir) SU.v.dir = (SU.probe.home || (SU.probe.os === "windows" ? "C:\\Users\\me" : "/home/me")) + sep + "awesome-agent-dashboard";
  suRender(); suRepo();
}
const suFroms = () => !window.FB || !FB.signedIn() ? [] : sendBoxes().filter((b) => b.online && FB.boxes().includes(b.name)).map((b) => b.name);
// why the list is empty, one cause a line: not signed in, no box plugged in, or boxes plugged in but none online
function suNoFrom() {
  if (!window.FB || !FB.signedIn()) return "hayaku is not signed in: MENU > Sign in with Google, then open CONFIG again";
  const n = FB.boxes().length;
  if (!n) return authError ? `signed in, but the box list could not be read (${String(authError).slice(0, 80)})` : "signed in, but no box is plugged in on the dashboard yet";
  return `signed in, ${n} box${n === 1 ? "" : "es"} plugged in, none online now: start a bridge on one of them`;
}
// the 5 shared lines in full and the page key's last 4, read once at RUN or DRY RUN (the owner's pick: "Copy 5, key from hayaku")
async function suShared() {
  if (!SU.v.from) throw new Error("no box to copy the shared settings from");
  const ks = await FB.envKeys(SU.v.from), one = (n) => ks.find((k) => k.name === n) || {};
  const shared = {};
  for (const n of ["FIREBASE_PROJECT_ID", "VITE_FIREBASE_PROJECT_ID", "VITE_FIREBASE_AUTH_DOMAIN", "OWNER_EMAIL", "SITE_ORIGINS"]) shared[n] = one(n).value || "";
  return { shared, last4: one("VITE_FIREBASE_API_KEY").last4 || "" };
}
let suRepoT = null;
function suRepo() {   // the folder's state, asked once the path is a real absolute path (and the host is set, over ssh)
  clearTimeout(suRepoT); SU.repo = null;
  if (suBad("dir") || suBad("host")) return suRender();
  suRepoT = setTimeout(async () => {
    const want = SU.v.dir + "|" + suHost();
    try { const r = await invoke("setup_repo", { dir: SU.v.dir.trim(), host: suHost() }); if (want === SU.v.dir + "|" + suHost()) SU.repo = r; }
    catch (e) { SU.repo = { err: String(e).slice(0, 100) }; }
    suRender();
  }, 400);
}
function suField(k, label, ph, note) {
  const bad = SU.v[k] && suBad(k);
  return `<div class="sk">${label}</div><input data-s="${k}" value="${esc(SU.v[k])}" placeholder="${esc(ph)}" spellcheck="false" class="${bad ? "bad" : ""}">`
    + `<div class="sn${bad ? " bad" : note && note.cls ? " " + note.cls : ""}">${esc(bad || (note && note.t) || "")}</div>`;
}
function suRepoNote() {
  const r = SU.repo;
  if (suBad("dir")) return null;
  if (!r) return { t: "checking the folder..." };
  if (r.err) return { t: r.err, cls: "bad" };
  if (r.script) return { t: `repo found${r.env ? ", .env found" : ", no .env: written at RUN or DRY RUN"} (${r.os})`, cls: "ok" };
  return { t: r.exists ? "folder is there but has no repo: pick an empty or new folder" : "repo not found: CLONE gets it", cls: "bad" };
}
function suRender() {
  const el = $("csetup");
  $("cbox").classList.toggle("setup", !!SU);
  el.hidden = !SU;
  if (!SU) return;
  const p = SU.probe || {};
  const where = SU.v.target === "ssh" ? `${SU.v.host || "a box"} over ssh` : `this box (${p.os || "..."})`;
  let h = `<div class="sh">${p.bridge ? "This box has a bridge. Set one up on another box, or here again." : `No bridge on this box (${p.os || "..."}). Set one up here.`}</div>`;
  if (SU.view === "ask") {
    h += `<div class="sk">WHERE</div><select data-s="target"><option value="here"${SU.v.target === "here" ? " selected" : ""}>this box (${p.os || "..."})</option>`
      + `<option value="ssh"${SU.v.target === "ssh" ? " selected" : ""}>another box over ssh (Linux, Mac)</option></select>`;
    if (SU.v.target === "ssh") h += suField("host", "SSH HOST", "linux or me@192.168.1.222", { t: "ssh with a key, no password prompt" });
    h += suField("name", "BOX NAME", "Mac-Studio", { t: "its name on the dashboard" }) + suField("url", "ADDRESS URL", "https://box2-files.example.com", { t: "this box's own tunnel address" })
      + suField("port", "PORT", "8793", { t: "the local port the address routes to" })
      + suField("roots", "WORK FOLDERS (WORK_ROOTS)", suPosix() ? "projects=/home/me/projects" : "projects=C:\\Users\\me\\Projects", { t: "folders runs may touch" })
      + suField("dir", "BRIDGE FOLDER", suPosix() ? "/home/me/awesome-agent-dashboard" : "C:\\Users\\me\\awesome-agent-dashboard", suRepoNote());
    const froms = suFroms();
    if (!froms.includes(SU.v.from)) SU.v.from = froms[0] || "";
    h += `<div class="sk">SHARED SETTINGS</div>` + (SU.repo && SU.repo.env ? `<div class="sn">the folder's own .env is kept</div>`
      : froms.length ? `<select data-s="from">${froms.map((n) => `<option${n === SU.v.from ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>`
        + `<div class="sn">from this box: Firebase project, auth domain, owner email, page origins; the page key from hayaku's sign-in, last 4 checked against the box</div>`
      : `<div class="sn bad">${esc(suNoFrom())}</div>`);
    const ready = ["host", "name", "url", "port", "roots", "dir"].every((k) => !suBad(k)) && SU.repo && SU.repo.script && (SU.repo.env || SU.v.from) && !SU.busy;
    const clone = SU.repo && !SU.repo.err && !SU.repo.script && !SU.repo.exists && !suBad("dir") && !SU.busy;
    h += `<div class="sbt"><button data-a="next"${ready ? "" : " disabled"}>NEXT</button>${clone ? `<button class="o" data-a="clone">CLONE</button>` : ""}<button class="g" data-a="cancel">CANCEL</button></div>`;
    if (SU.note) h += `<div class="sn ${SU.noteCls || ""}">${esc(SU.note)}</div>`;
    if (SU.log.length && SU.cloning) h += `<div class="slog">${esc(SU.log.slice(-6).join("\n"))}</div>`;
  } else if (SU.view === "review") {
    h += `<div class="sk">IT WILL RUN (${esc(where)})</div><div class="scmd">${esc(SU.cmd || "")}</div>`
      + `<div class="sn">only this script, from the list Rust allows; DRY RUN shows each step and changes nothing else${SU.repo && !SU.repo.env ? `; the new .env is written first, from ${esc(SU.v.from)}` : ""}</div>`
      + `<div class="sbt"><button data-a="run">RUN</button><button class="w" data-a="dry">DRY RUN</button><button class="g" data-a="back">BACK</button></div>`;
    if (SU.note) h += `<div class="sn ${SU.noteCls || ""}">${esc(SU.note)}</div>`;
  } else {
    h += `<div class="sk">${SU.dry ? "DRY RUN" : "SETUP"} · ${esc(SU.v.name)} · ${esc(where)}</div>`;
    h += SSTEPS.map((n, i) => { const st = SU.steps[i]; return `<div class="sst ${st.s}"><span>${{ ok: "✓", run: "●", wait: "○", skip: "↷", fail: "✕" }[st.s]} ${esc(n)}</span><span>${esc(st.note || "")}</span></div>`; }).join("");
    if (SU.login && SU.code == null) h += `<div class="sh">Sign in with Google in your browser, with the owner email.<div class="sbt"><button class="o" data-a="login">START LOGIN</button></div></div>`;
    if (SU.code != null) h += SU.code === 0
      ? `<div class="sn ok">${SU.dry ? (SU.wrote ? "Dry run done: only the new .env was written. RUN to set it up." : "Dry run done: nothing changed. RUN to set it up.") : "Bridge up. CONFIG lists its settings once the box shows on the dashboard."}</div>`
        + `<div class="sbt">${SU.dry ? `<button data-a="run">RUN</button>` : `<button data-a="settings">OPEN SETTINGS</button>`}<button class="g" data-a="back">BACK</button></div>`
      : `<div class="sn bad">Stopped (exit ${SU.code}): ${esc(SU.stop || "see the lines below")}</div><div class="sbt"><button class="g" data-a="back">BACK</button></div>`;
    h += `<div class="slog">${esc(SU.log.slice(-8).join("\n"))}</div>`;
  }
  const focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.s : null;
  const pos = focus ? document.activeElement.selectionStart : 0;
  if (el.innerHTML !== h) {
    el.innerHTML = h;
    if (focus) { const f = el.querySelector(`[data-s="${focus}"]`); if (f) { f.focus(); try { f.setSelectionRange(pos, pos); } catch (_) {} } }
    if (shown === "config") fit();
  }
}
function suLine(l) {   // one output line of setup-box: "== N. ..." starts a step; STOP: ends it; the sign-in link opens START LOGIN
  if (!SU) return;
  SU.log.push(l); if (SU.log.length > 200) SU.log.shift();
  const m = /^== (\d)\./.exec(l);
  if (m) {
    const i = +m[1] - 1;
    for (let j = 0; j < i; j++) if (SU.steps[j].s === "run") SU.steps[j].s = "ok";
    SU.steps[i] = { s: "run", note: "" }; SU.cur = i;
  } else if (SU.cur != null && l.trim() && !/^Unplug later/.test(l)) {
    const st = SU.steps[SU.cur];
    if (/^STOP:/.test(l)) { st.s = "fail"; SU.stop = l.slice(5).trim(); }
    else { if (/already|skipped|not checked/i.test(l)) st.s = "skip"; st.note = l.trim().slice(0, 80); }
  }
  const lg = /(http:\/\/localhost:(\d+)\/)/.exec(l);
  if (lg) SU.login = +lg[2];
  if (SU.cur === 4 || (SU.cur > 3 && SU.steps[3].s !== "run")) SU.login = null;
  suRender();
}
T.event.listen("setup-line", (e) => suLine(String(e.payload)));
async function suClone() {
  SU.busy = true; SU.cloning = true; SU.log = []; SU.note = "cloning the repo..."; SU.noteCls = ""; suRender();
  try {
    const code = await invoke("setup_clone", { dir: SU.v.dir.trim(), host: suHost() });
    SU.note = code === 0 ? "cloned" : `git clone ended with ${code}`; SU.noteCls = code === 0 ? "ok" : "bad";
  } catch (e) { SU.note = "not cloned: " + String(e).slice(0, 100); SU.noteCls = "bad"; }
  SU.busy = false; SU.cloning = false; suRepo();
}
const suArgs = (dry) => ({ dir: SU.v.dir.trim(), url: SU.v.url.trim(), roots: SU.v.roots.trim(), name: SU.v.name.trim(), port: +SU.v.port, dry, host: suHost() });
async function suRun(dry) {
  SU.view = "run"; SU.dry = dry; SU.code = null; SU.stop = ""; SU.login = null; SU.cur = null; SU.log = []; SU.wrote = false;
  SU.steps = SSTEPS.map(() => ({ s: "wait", note: "" })); suRender();
  try {
    if (SU.repo && !SU.repo.env) { suLine("hayaku: " + await invoke("setup_env", { dir: SU.v.dir.trim(), host: suHost(), ...(await suShared()) })); SU.repo.env = true; SU.wrote = true; }
    SU.code = await invoke("setup_run", suArgs(dry));
  } catch (e) { SU.code = -1; SU.stop = String(e).slice(0, 120); }
  if (SU.code === 0) SU.steps.forEach((st) => { if (st.s === "run") st.s = "ok"; });
  else if (SU.cur != null && SU.steps[SU.cur].s === "run") SU.steps[SU.cur].s = "fail";
  SU.login = null; suRender();
  if (SU.code === 0 && !dry) setTimeout(() => suProbe(), 3000);
}
$("csetup").addEventListener("input", (e) => {
  const k = e.target.dataset.s; if (!k || !SU) return;
  SU.v[k] = e.target.value; SU.note = "";
  if (k === "dir" || k === "host" || k === "target") suRepo(); else suRender();
});
$("csetup").addEventListener("change", (e) => { if (e.target.dataset.s === "from" && SU) { SU.v.from = e.target.value; suRender(); return; }
  if (e.target.dataset.s === "target" && SU) { SU.v.target = e.target.value; SU.v.dir = ""; suProbe(); } });
$("csetup").addEventListener("click", async (e) => {
  const a = e.target.dataset && e.target.dataset.a; if (!a || !SU || e.target.disabled) return;
  if (a === "cancel") { SU = null; suRender(); return cfgLoad(); }
  if (a === "clone") return suClone();
  if (a === "next") {
    try { SU.cmd = await invoke("setup_command", suArgs(false)); SU.note = ""; SU.view = "review"; }
    catch (err) { SU.note = String(err); SU.noteCls = "bad"; }
    return suRender();
  }
  if (a === "back") { SU.view = "ask"; SU.note = ""; return suRepo(); }
  if (a === "run" || a === "dry") return suRun(a === "dry");
  if (a === "login" && SU.login) return invoke("setup_login", { port: SU.login }).catch(() => {});
  if (a === "settings") { SU = null; suRender(); return cfgLoad(); }
});
function suOpen() {
  SU = { view: "ask", probe: null, v: { target: "here", host: "", name: "", url: "", port: "8793", roots: "", dir: "", from: "" }, repo: null, note: "", log: [], steps: [] };
  suRender(); suProbe();
}
$("csopen").addEventListener("click", suOpen);
async function suAuto() {   // CONFIG opens SET UP BRIDGE by itself when this box has no bridge
  const p = await invoke("setup_probe").catch(() => null);
  $("crl").hidden = !(p && p.os === "linux");   // REMOVE THIS BOX: Linux and WSL only (the owner's answer, 2026-12-09)
  if (p && !p.bridge && layer === "config" && !SU) { suOpen(); }
}
window.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || layer !== "config") return;
  if (SU && SU.view !== "run") { SU = null; suRender(); cfgLoad(); fit(); return; }
  if (RM && RM.view !== "gone") { RM = null; rmRender(); return; }
  if (cConf) { cConf = null; cfgRender(); fit(); } else go("menu");
});

// REMOVE THIS BOX. The owner's words, 2026-12-09: "I'll need the remove script to remove hayaku, every files, every
// installation expect python, remove tunnel, credentials, plug out everything when I leave, this remove button I'll
// need it stay inside hayaku config page with double confim before execute." Answers: "List, then type the box name",
// "Linux and WSL only". Press 1: bridge/remove-box.sh --list shows what goes, NEXT. Press 2: works only once the box's
// name is typed. Rust starts the script as its own systemd unit, so it goes on when hayaku stops.
let RM = null;   // {view: list | type | gone, name, lines, typed, err, busy, log}
async function rmOpen() {
  RM = { view: "list", name: "", lines: [], typed: "", err: "", busy: true, log: "" };
  rmRender();
  try { const r = await invoke("remove_list"); RM.name = r.name || ""; RM.lines = r.lines || []; }
  catch (e) { RM.err = String(e); }
  RM.busy = false; rmRender();
}
function rmRender() {
  const el = $("cremove");
  $("cbox").classList.toggle("remove", !!RM);
  el.hidden = !RM;
  if (!RM) { cfgLoad(); fit(); return; }
  let h = `<div class="sh">REMOVE THIS BOX: everything the install put here goes, Python stays</div>`;
  if (RM.err) h += `<div class="sn bad">${esc(RM.err)}</div>`;
  if (RM.view === "list") {
    h += RM.busy ? `<div class="sn">reading what is on this box...</div>`
      : `<div class="sk">1 OF 2 · WHAT GOES FROM ${esc(RM.name)}</div><div class="rml">`
        + RM.lines.map((l) => `<div class="sn${l.startsWith("!") ? " bad" : ""}">${esc((l.startsWith("!") ? "⚠ " : "· ") + l.replace(/^[-!] /, ""))}</div>`).join("") + `</div>`;
    h += `<div class="sbt"><button class="r" data-r="next"${RM.busy || !RM.name ? " disabled" : ""}>NEXT</button><button class="g" data-r="cancel">CANCEL</button></div>`;
  } else if (RM.view === "type") {
    h += `<div class="sk">2 OF 2 · TYPE THE BOX NAME TO REMOVE IT: ${esc(RM.name)}</div>`
      + `<input data-r="typed" autocomplete="off" spellcheck="false" placeholder="${esc(RM.name)}" value="${esc(RM.typed)}">`
      + `<div class="sn">hayaku stops; the removal goes on by itself and writes a log</div>`
      + `<div class="sbt"><button class="r" data-r="go"${RM.typed === RM.name && !RM.busy ? "" : " disabled"}>REMOVE EVERYTHING</button><button class="g" data-r="back">BACK</button></div>`;
  } else {
    h += `<div class="sn ok">Removing ${esc(RM.name)}. hayaku stops in a moment.</div><div class="sn">Log: ${esc(RM.log)}</div>`;
  }
  el.innerHTML = h;
  if (RM.view === "type") { const i = el.querySelector("input"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
  fit();
}
$("cropen").addEventListener("click", () => { if (!SU) rmOpen(); });
$("cremove").addEventListener("input", (e) => {
  if (!RM || e.target.dataset.r !== "typed") return;
  RM.typed = e.target.value;
  const b = $("cremove").querySelector('button[data-r="go"]');
  if (b) b.disabled = !(RM.typed === RM.name && !RM.busy);   // no new render: the field keeps its caret
});
$("cremove").addEventListener("click", async (e) => {
  const a = e.target.dataset && e.target.dataset.r; if (!a || !RM || e.target.disabled) return;
  if (a === "cancel") { RM = null; return rmRender(); }
  if (a === "next") { RM.view = "type"; RM.typed = ""; return rmRender(); }
  if (a === "back") { RM.view = "list"; return rmRender(); }
  if (a === "go" && RM.typed === RM.name) {
    RM.busy = true; rmRender();
    try { RM.log = await invoke("remove_run", { name: RM.typed }); RM.view = "gone"; RM.err = ""; }
    catch (err) { RM.err = String(err); }
    RM.busy = false; rmRender();
  }
});

// ALARM (ring node 7). The owner, 2026-12-11: "I want hayaku has a alarm clock built-in which use system clock and use
// exact input timer and countdown timer, display in another bubble in hayaku menu".
// Every alarm keeps its ring time as a system-clock epoch (ms): an exact-time alarm from the typed HH:MM:SS (today, or
// tomorrow when that time has passed), a countdown from now + its length. A worker ticks every 100 ms (tick.js; a page
// timer slows down while hayaku is hidden) and an alarm rings when Date.now() reaches its time, so a clock change or a
// sleep never shifts it. Kept in localStorage: one that came due while hayaku was off rings at the next start, marked late.
// Ringing: a beep each second (5 min at most), the ring node pulses orange, a notice shows and hayaku comes out of
// hiding; STOP, the notice's x or a click on the notice stops it.
const AL_SOUND_MS = 5 * 60 * 1000;
let alList = ntRead("alarms", []);   // { id, kind: "at" | "cd", label, due (ms) | left (ms, paused), total (cd, ms), ringing (ms), late (ms) }
let alSayT = "", alSayK = "", alBeepAt = 0, alCtx = null, alShape = "";
const alPad = (n) => String(n).padStart(2, "0");
const alHms = (ms) => { const d = new Date(ms); return `${alPad(d.getHours())}:${alPad(d.getMinutes())}:${alPad(d.getSeconds())}`; };
function alFmt(ms) {   // a length, rounded up to the second: 4:05 or 1:04:05
  const s = Math.max(0, Math.ceil(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return (h ? `${h}:${alPad(m)}` : `${m}`) + `:${alPad(s % 60)}`;
}
function alSave() { localStorage.setItem("alarms", JSON.stringify(alList)); }
function alSay(t, k = "ok") { alSayT = t; alSayK = k; const el = $("asay"); el.className = "asay " + k; setText(el, t); if (shown === "alarm") fit(); }
// the sound: WebAudio beeps (no file); the context is made on a press (SET, START) so the page may play it later
function alAudio() { try { alCtx = alCtx || new AudioContext(); if (alCtx.state === "suspended") alCtx.resume(); } catch (_) { alCtx = null; } return alCtx; }
function alBeep() {
  const c = alAudio(); if (!c || c.state !== "running") return;
  const t = c.currentTime;
  for (const [d, f] of [[0, 880], [0.18, 880], [0.36, 1175]]) {
    const o = c.createOscillator(), g = c.createGain();
    o.type = "square"; o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, t + d); g.gain.exponentialRampToValueAtTime(0.2, t + d + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + d + 0.15);
    o.connect(g).connect(c.destination); o.start(t + d); o.stop(t + d + 0.16);
  }
}
const alId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
function alSetAt() {
  alAudio();
  const v = $("aat").value, m = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(v);
  if (!m) return alSay("type a time first (hours, minutes, seconds)", "bad");
  const now = Date.now(), d = new Date(now);
  d.setHours(+m[1], +m[2], +(m[3] || 0), 0);
  if (d.getTime() <= now) d.setDate(d.getDate() + 1);   // the time passed today: tomorrow
  const a = { id: alId(), kind: "at", label: $("aatl").value.trim(), due: d.getTime() };
  alList.push(a); alSave(); $("aatl").value = "";
  alSay(`rings ${alHms(a.due)} ${new Date(now).getDate() === d.getDate() ? "today" : "tomorrow"} (in ${alFmt(a.due - now)})`);
  alRender();
}
function alStart(sec, label) {
  alAudio();
  if (!(sec > 0)) return alSay("set hours, minutes or seconds first", "bad");
  if (sec > 99 * 3600 + 59 * 60 + 59) return alSay("99:59:59 at most", "bad");
  const now = Date.now(), a = { id: alId(), kind: "cd", label: label || "", total: sec * 1000, due: now + sec * 1000 };
  alList.push(a); alSave();
  alSay(`${alFmt(a.total)} countdown, rings ${alHms(a.due)}`);
  alRender();
}
function alStartTyped() {
  const n = (id) => Math.max(0, Math.floor(Number($(id).value) || 0));
  alStart(n("ah") * 3600 + n("am") * 60 + n("as"), $("acdl").value.trim());
  if (alSayK === "ok") for (const id of ["ah", "am", "as", "acdl"]) $(id).value = "";
}
function alPause(a) {
  const now = Date.now();
  if (a.due != null) { a.left = Math.max(0, a.due - now); a.due = null; }
  else { a.due = now + (a.left || 0); delete a.left; }
  alSave(); alRender();
}
function alAgain(a) { alStop(a.id); alStart(a.total / 1000, a.label); }
function alStop(id, fromNotice) {
  const i = alList.findIndex((a) => a.id === id);
  if (i < 0) return;
  alList.splice(i, 1); alSave();
  if (!fromNotice) { const n = ntList.find((x) => x.id === "alarm-" + id); if (n) noticeDrop(n); }
  alRender();
}
function alRing(a, now) {
  a.ringing = now; if (now - a.due > 2000) a.late = now - a.due;   // came due while hayaku was off or asleep
  alSave();
  const title = a.kind === "at" ? `Alarm ${alHms(a.due)}` : `Countdown ${alFmt(a.total)} done`;
  const text = (a.label ? a.label + "\n\n" : "") + (a.late ? `Late by ${alFmt(a.late)}: hayaku was off or asleep at ${alHms(a.due)}.\n\n` : "")
    + "Click or close this notice to stop the alarm.";
  const id = "alarm-" + a.id;
  if (!ntList.some((n) => n.id === id)) {
    ntList.unshift({ id, local: true, alarmId: a.id, title, text, at: new Date(now).toISOString() });
    ntFull.set(id, text); ntAt = 0; noticeShow();
  }
  invoke("menu_do", { id: "show" }).catch(() => {});   // out of hiding
  alRender();
}
// the list: drawn when its shape changes (an alarm added, paused, ringing, gone); the times are set each tick
function alRender() {
  const n = alList.length, ring = alList.some((a) => a.ringing);
  $("b7n").hidden = !n; setText($("b7n"), String(n || ""));
  $("b7").classList.toggle("ring", ring);
  setText($("b7t"), ring ? "RINGING" : "ALARM");
  if (layer !== "alarm") { alShape = ""; return; }
  const shape = JSON.stringify(alList.map((a) => [a.id, a.due == null, !!a.ringing]));
  if (shape === alShape) return;
  alShape = shape;
  const bt = (act, id, label, cls = "") => `<button type="button" class="${cls}" data-a="${act}" data-id="${esc(id)}">${esc(label)}</button>`;
  const rows = [...alList].sort((x, y) => (y.ringing ? 1 : 0) - (x.ringing ? 1 : 0) || (x.due ?? Infinity) - (y.due ?? Infinity));
  setText($("alh"), `RUNNING (${n})`);
  $("alist").innerHTML = !n ? `<div class="anone">no alarm or countdown</div>` : rows.map((a) => {
    const what = a.kind === "at" ? `at ${alHms(a.due)}` : `${alFmt(a.total)}`;
    const cls = "aitem" + (a.ringing ? " ring" : a.due == null ? " paused" : "");
    const btns = a.ringing ? bt("stop", a.id, "STOP", "o") + (a.kind === "cd" ? bt("again", a.id, "AGAIN", "g") : "")
      : (a.kind === "cd" ? bt("pause", a.id, a.due == null ? "RESUME" : "PAUSE", "g") : "") + bt("del", a.id, "✕", "r");
    return `<div class="${cls}"><span class="ak${a.kind === "cd" ? " cd" : ""}">${a.kind === "at" ? "AT" : "CD"}</span>`
      + `<span class="an">${esc(a.label || (a.kind === "at" ? "alarm" : "countdown"))} <i>${esc(what)}</i></span>`
      + `<span class="aleft" data-left="${esc(a.id)}"></span><div class="sbt">${btns}</div></div>`;
  }).join("");
  alLive(Date.now());
  if (shown === "alarm") fit();
}
function alLive(now) {
  setText($("anow"), alHms(now)); setText($("aclock"), alHms(now));
  setText($("adate"), new Date(now).toLocaleDateString(undefined, { weekday: "short", year: "numeric", month: "short", day: "numeric" }));
  for (const el of $("alist").querySelectorAll("[data-left]")) {
    const a = alList.find((x) => x.id === el.dataset.left);
    if (a) setText(el, a.ringing ? "00:00" : alFmt(a.due == null ? a.left : a.due - now));
  }
}
function alTick() {
  const now = Date.now();
  for (const a of alList) if (!a.ringing && a.due != null && now >= a.due) alRing(a, now);
  if (alList.some((a) => a.ringing && now - a.ringing < AL_SOUND_MS) && now - alBeepAt >= 1000) { alBeepAt = now; alBeep(); }
  if (layer === "alarm") alLive(now);
}
function alarmOn() { alShape = ""; alRender(); alSay(alSayT, alSayK); }
$("aset").addEventListener("click", alSetAt);
$("astart").addEventListener("click", alStartTyped);
$("aquick").addEventListener("click", (e) => { const b = e.target.closest("button[data-q]"); if (b) alStart(Number(b.dataset.q), $("acdl").value.trim()); });
$("alist").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-a]"); if (!b) return;
  const a = alList.find((x) => x.id === b.dataset.id); if (!a) return;
  if (b.dataset.a === "pause") alPause(a);
  else if (b.dataset.a === "again") alAgain(a);
  else alStop(a.id);   // stop, del
});
for (const id of ["aat", "aatl"]) $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") alSetAt(); });
for (const id of ["ah", "am", "as", "acdl"]) $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") alStartTyped(); });
window.addEventListener("keydown", (e) => { if (e.key === "Escape" && layer === "alarm") go("menu"); });
(() => {   // a worker that fails to load falls back to a page timer
  let live = false;
  try { const w = new Worker("tick.js"); w.onmessage = () => { live = true; alTick(); }; w.onerror = () => { if (!live) setInterval(alTick, 100); }; }
  catch (_) { setInterval(alTick, 100); }
})();
for (const a of alList) if (a.ringing) { delete a.ringing; a.due = a.due ?? Date.now(); }   // rang before a restart: rings again
alRender(); alTick();
