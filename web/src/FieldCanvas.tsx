// The field drawn by code on a canvas: one room per plan, each as wide as its workers need, a room lead in each and
// the field lead at the board (the owner, 2026-12-08: "each plan is a small room inside the big field, and the small
// room expand when more agent work in it, the orchestrator will have sub level inside each room"). The text sits over
// the canvas as plain HTML so it stays sharp. Used by the Office tab's Now (OfficeField.tsx) and the guest page.
import { useEffect, useRef } from "react";
import { CELLH, CELLW, PAD, ROOM_HEAD, WALL, deskAt, layoutRooms, roomSize } from "./field";
import { getSettings } from "./prefs";

export type CWorker = { key: string; top: string; line: string; needs: boolean; kind: string; colour?: string }; // colour: its bridge's (the owner, 2026-12-08: "which agent run on which bridge will need to have that bridge color")
export type CRoom = { key: string; name: string; lead: boolean; workers: CWorker[] };
// A field lead: one per bridge that is on, in that bridge's colour, with its shown name (the owner, 2026-12-09: "the
// field lead icon in office not showing how many bridge currently online with each color and name from each bridge").
export type CLead = { key: string; name: string; colour: string };
export type Hit = { t: "worker"; room: string; worker: string } | { t: "lead"; room: string } | { t: "main" } | { t: "review"; i: number };

export const ROOM_COLOURS = ["#e8744c", "#6cc24a", "#c96fe0", "#e0c040", "#4cc0d8", "#e86a9a"];
const SHIRTS = ["#4c9be8", "#2fbf9b", "#d4708f", "#8f84e8", "#e8744c", "#e0a33a", "#6cc24a", "#c9c9d6"];
const HAIRS = ["#2b1d14", "#5a3a1e", "#111118", "#8a5a2a", "#c9a15a", "#40304e"];
const hash = (s: string) => { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return h; };
export const colourOf = (key: string) => ROOM_COLOURS[hash(key || "none") % ROOM_COLOURS.length];

// leads: the bridges that are on, of leadTotal pinged ones; undefined (the guest page) draws the one lead with no bridge.
export function FieldCanvas({ rooms, review, leadName, tag, onHit, leads, leadTotal }: { rooms: CRoom[]; review: number; leadName: string; tag: string; onHit?: (h: Hit) => void; leads?: CLead[]; leadTotal?: number }) {
  const boxRef = useRef<HTMLDivElement>(null), cvRef = useRef<HTMLCanvasElement>(null), labsRef = useRef<HTMLDivElement>(null), tagRef = useRef<HTMLDivElement>(null);
  const live = useRef({ rooms, review, leadName, tag, onHit, leads, leadTotal });
  live.current = { rooms, review, leadName, tag, onHit, leads, leadTotal };
  const hits = useRef<{ x: number; y: number; w: number; h: number; hit: Hit }[]>([]);
  const size = useRef({ W: 472, H: 200 });
  // P4 (the owner, 2026-12-12: "Layout makes room (code)"): each label's height, in canvas units, read after the last
  // frame; the next frame grows the wall, a room's name strip and its desk rows so every label has its own room.
  const fit = useRef({ main: 0, bridge: 0, room: {} as Record<string, number>, work: {} as Record<string, number> });

  useEffect(() => {
    const cv = cvRef.current!, box = boxRef.current!, labs = labsRef.current!, g = cv.getContext("2d")!;
    const labels: Record<string, HTMLDivElement> = {}, widths: Record<string, number> = {};
    const still = getSettings().reduceMotion;
    let raf = 0, seen: Record<string, 1> = {};
    const R = (x: number, y: number, w: number, h: number, c: string) => { g.fillStyle = c; g.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h)); };
    const lab = (id: string, cls: string, top: string, bottom: string, x: number, y: number, w: number, W: number, H: number, bc = "") => {
      let el = labels[id];
      if (!el) { el = labels[id] = document.createElement("div"); el.append(document.createElement("b"), document.createElement("span")); labs.appendChild(el); }
      const c = "of-lab " + cls;
      if (el.className !== c) el.className = c;
      el.hidden = false; el.style.width = (w / W) * 100 + "%"; el.style.left = (x / W) * 100 + "%"; el.style.top = (y / H) * 100 + "%";
      if (el.firstChild!.textContent !== top) el.firstChild!.textContent = top;
      if (el.lastChild!.textContent !== bottom) el.lastChild!.textContent = bottom;
      if ((el.dataset.bc ?? "") !== bc) { el.dataset.bc = bc; if (bc) el.style.setProperty("--bc", bc); else el.style.removeProperty("--bc"); }
      seen[id] = 1;
    };
    const person = (x: number, y: number, shirt: string, cap: string, step: number) => {
      R(x - 1, y - 1, 10, 3, cap); R(x, y + 2, 8, 5, "#e9b98f"); R(x + 2, y + 4, 1, 1, "#1a1a1a"); R(x + 5, y + 4, 1, 1, "#1a1a1a"); R(x - 1, y + 7, 10, 5, shirt);
      R(x + (step ? 0 : 1), y + 12, 3, 2, "#20202a"); R(x + (step ? 5 : 4), y + 12, 3, 2, "#20202a");
    };
    function draw(now: number) {
      const L = live.current, fcols = box.clientWidth > 0 && box.clientWidth < 520 ? 3 : 6;
      // each room eases to the width its workers need, so it is seen to grow and shrink
      const want = L.rooms.map((r) => roomSize(r.workers.length).w);
      L.rooms.forEach((r, i) => {
        const w = widths[r.key];
        widths[r.key] = w === undefined || still ? want[i] : Math.abs(w - want[i]) < 0.5 ? want[i] : w + (want[i] - w) * 0.14;
      });
      for (const k of Object.keys(widths)) if (!L.rooms.some((r) => r.key === k)) delete widths[k];
      const F = fit.current, ly = Math.max(WALL - 17, Math.ceil(5 + F.main + 2)), wallH = Math.max(WALL, ly + 17);
      const top = Math.max(wallH + 12, Math.ceil(ly + 14 + F.bridge + 4));
      const strip = (key: string) => Math.max(14, Math.ceil(F.room[key] ?? 0));
      const lay = layoutRooms(L.rooms.map((r) => r.workers.length), fcols, L.rooms.map((r) => widths[r.key]), {
        top, heads: L.rooms.map((r) => Math.max(ROOM_HEAD, strip(r.key) + 18)), cellHs: L.rooms.map((r) => Math.max(CELLH, Math.ceil(41 + (F.work[r.key] ?? 0) + 2))),
      }), W = lay.W, H = Math.round(lay.H);
      size.current = { W, H };
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      const board = { x: 40, w: fcols > 3 ? 100 : 62 }, sh = { x: W - 66, w: 56 };
      for (let y = wallH; y < H; y += 16) for (let x = 0; x < W; x += 16) R(x, y, 16, 16, ((x + y - wallH) / 16) % 2 ? "#2c2a33" : "#32303a");
      R(0, 0, W, wallH, "#2a2438"); R(0, wallH - 3, W, 3, "#1b1726"); R(12, 16, 20, wallH - 16, "#3a2616"); R(14, 18, 16, wallH - 18, "#7a4f2c"); R(26, 33, 2, 2, "#e0c060");
      R(board.x, 5, board.w, 39, "#5a4630"); R(board.x + 2, 7, board.w - 4, 9, "#2f6f8f"); R(board.x + 2, 17, board.w - 4, 25, "#b89468");
      // the field board: one row per room, a paper per worker in the room's colour
      L.rooms.slice(0, 3).forEach((r, i) => { for (let q = 0; q < Math.min(r.workers.length, Math.floor((board.w - 8) / 8)); q++) R(board.x + 4 + q * 8, 18 + i * 8, 6, 7, colourOf(r.key)); });
      R(sh.x, 5, sh.w, 37, "#3a2c44"); R(sh.x + 2, 7, sh.w - 4, 9, "#8f5a1a"); R(sh.x, 38, sh.w, 4, "#7a4f2c");
      const hs: typeof hits.current = [];
      seen = {};
      for (let i = 0; i < L.review && i < 5; i++) { const px = sh.x + 5 + i * 9; R(px, 27, 7, 11, "#e0a33a"); R(px + 1, 29, 5, 1, "#7a5510"); hs.push({ x: px - 2, y: 20, w: 11, h: 22, hit: { t: "review", i } }); }
      const lx = board.x + board.w + 14;
      const walk = still ? 0 : Math.floor(now / 300) % 2;
      if (!L.leads) {
        person(lx, ly, "#f0f0f0", "#ffffff", walk);
        hs.push({ x: lx - 6, y: ly - 6, w: 22, h: 26, hit: { t: "main" } });
        lab("main", "room main", L.leadName, "", lx + 46, ly + 2, 84, W, H);
      } else {
        // one lead per bridge that is on: white cap, the shirt in the bridge's colour, its shown name under it
        const avail = sh.x - 8 - lx, n = L.leads.length, total = L.leadTotal ?? n, slot = Math.max(12, Math.min(64, avail / Math.max(1, n)));
        const count = total === 0 ? "no bridge plugged in" : `${n} of ${total}${fcols > 3 ? " bridges" : ""} on`;
        lab("main", "room main", L.leadName, count, lx + avail / 2, 5, avail, W, H);
        if (n === 0) { person(lx + slot / 2 - 4, ly, "#55555f", "#8a8a96", 0); hs.push({ x: lx + slot / 2 - 10, y: ly - 6, w: 20, h: 26, hit: { t: "main" } }); }
        L.leads.forEach((b, i) => {
          const cx = lx + slot * i + slot / 2;
          if (cx + 6 > sh.x) return; // more bridges than the wall holds: the count and the legend still name every one
          person(cx - 4, ly, b.colour, "#ffffff", walk);
          hs.push({ x: cx - slot / 2, y: ly - 6, w: slot, h: 26, hit: { t: "main" } });
          lab("lead:" + b.key, "bridge", b.name, "", cx, ly + 14, slot - 1, W, H, b.colour); // the whole name; it wraps and the wall grows to hold it (P4)
        });
      }
      lab("capB", "cap", "WORK, ALL ROOMS", "", board.x + board.w / 2, 7, board.w, W, H);
      lab("capR", "cap", "REVIEW " + L.review, "", sh.x + sh.w / 2, 7, sh.w, W, H);
      L.rooms.forEach((r, i) => {
        const b = lay.rects[i], col = colourOf(r.key);
        R(b.x, b.y, b.w, b.h, col); R(b.x + 2, b.y + 2, b.w - 4, b.h - 4, "#3b3348");
        for (let ty = b.y + strip(r.key) + 2; ty < b.y + b.h - 2; ty += 16) for (let tx = b.x + 2; tx < b.x + b.w - 2; tx += 16)
          if (((tx - b.x - 2) / 16 + (ty - b.y) / 16) % 2 < 1) R(tx, ty, Math.min(16, b.x + b.w - 2 - tx), Math.min(16, b.y + b.h - 2 - ty), "#423a52");
        const sh2 = strip(r.key), hy = b.y + sh2 + 4; // the name strip as tall as the whole name needs (P4: no cut name)
        R(b.x + 2, b.y + 2, b.w - 4, sh2, "#1f1a2b"); R(b.x + b.w / 2 - 7, b.y, 14, 2, "#32303a"); // the name strip and the door
        lab("room:" + r.key, "room", r.name, "", b.x + b.w / 2, b.y + 2, b.w - 6, W, H);
        person(b.x + 6, hy, "#d8d8e4", col, 0); // the room lead, in the room's colour
        if (r.lead) { R(b.x + 15, hy - 3, 3, 3, "#ffe066"); R(b.x + 16, hy - 4, 1, 5, "#ffe066"); R(b.x + 14, hy - 2, 5, 1, "#ffe066"); } // it decides (B is on)
        hs.push({ x: b.x + 1, y: hy - 4, w: 20, h: 22, hit: { t: "lead", room: r.key } });
        r.workers.forEach((a, j) => {
          const d = deskAt(b, j);
          if (d.cx + 20 > b.x + b.w) return; // the room is still growing: the desk shows when the wall has passed it
          R(d.x, d.y, 40, 9, "#9a6a44"); R(d.x, d.y + 9, 40, 7, "#6b4429"); R(d.x + 2, d.y + 16, 3, 6, "#4a2f1c"); R(d.x + 35, d.y + 16, 3, 6, "#4a2f1c"); R(d.x + 13, d.y - 10, 14, 10, "#15151c");
          if (a.needs) { R(d.x + 14, d.y - 9, 12, 8, "#e0a33a"); R(d.x + 19, d.y - 8, 2, 4, "#1a1a1a"); R(d.x + 19, d.y - 3, 2, 1, "#1a1a1a"); }
          else { R(d.x + 14, d.y - 9, 12, 8, "#0d2a24"); for (let q = 0; q < 3; q++) R(d.x + 15, d.y - 8 + ((q * 3 + (still ? 0 : Math.floor(now / 180))) % 8), 4 + ((q * 5 + j) % 6), 1, "#2fbf9b"); }
          R(d.x + 3, d.y + 1, 6, 7, a.kind === "write" ? "#4c9be8" : a.kind === "check" ? "#8f84e8" : "#e8e8ee");
          const h = hash(a.key), ax = d.cx - 4, ay = d.y + 12, bob = !still && !a.needs && Math.floor(now / 420 + j) % 2 ? 1 : 0;
          R(ax - 1, ay + 7, 10, 8, "#2a2a36"); R(ax, ay + bob, 8, 6, HAIRS[(h >> 4) % HAIRS.length]); R(ax + 2, ay + 6 + bob, 4, 1, "#e9b98f");
          R(ax - 1, ay + 7 + bob, 10, 5 - bob, a.colour ?? SHIRTS[h % SHIRTS.length]); R(ax, ay + 12, 8, 3, "#2a2a36");
          if (a.colour) R(d.x, d.y + 7, 40, 2, a.colour); // the desk edge in the bridge's colour too, so it reads behind the screen
          hs.push({ x: d.x - 4, y: d.y - 12, w: 48, h: 44, hit: { t: "worker", room: r.key, worker: a.key } });
          lab("w:" + r.key + ":" + a.key, a.needs ? "needs fast" : "working fast", a.top, a.line, d.cx, ay + 17, CELLW - 4, W, H, a.colour ?? "");
        });
      });
      for (const k of Object.keys(labels)) if (!seen[k]) labels[k].hidden = true;
      // read each label's height for the next frame (canvas units: css px over the drawn scale)
      const k = box.clientWidth > 0 ? box.clientWidth / W : 0;
      if (k > 0) {
        const hOf = (id: string) => (labels[id] && !labels[id].hidden ? labels[id].offsetHeight / k : 0);
        const next = { main: hOf("main"), bridge: 0, room: {} as Record<string, number>, work: {} as Record<string, number> };
        for (const id of Object.keys(labels)) {
          if (id.startsWith("lead:")) next.bridge = Math.max(next.bridge, hOf(id));
          else if (id.startsWith("room:")) next.room[id.slice(5)] = hOf(id);
          else if (id.startsWith("w:")) { const r = live.current.rooms.find((x) => id.startsWith("w:" + x.key + ":")); if (r) next.work[r.key] = Math.max(next.work[r.key] ?? 0, hOf(id)); }
        }
        fit.current = next;
      }
      hits.current = hs;
      if (tagRef.current && tagRef.current.textContent !== L.tag) tagRef.current.textContent = L.tag;
    }
    const frame = (now: number) => { draw(now); raf = requestAnimationFrame(frame); };
    // a hook for checks without a moving screen (a headless browser draws no frames): draw n frames by code
    (box as HTMLDivElement & { fieldStep?: (n: number) => void }).fieldStep = (n) => { for (let i = 0; i < n; i++) draw(i * 16); };
    draw(0);
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); for (const k of Object.keys(labels)) labels[k].remove(); };
  }, []);

  const click = (e: React.MouseEvent) => {
    const r = cvRef.current!.getBoundingClientRect(), { W, H } = size.current, x = ((e.clientX - r.left) / r.width) * W, y = ((e.clientY - r.top) / r.height) * H;
    const h = hits.current.find((k) => x >= k.x && x <= k.x + k.w && y >= k.y && y <= k.y + k.h);
    if (h) live.current.onHit?.(h.hit);
  };
  return (
    <div className="of-room of-field" ref={boxRef} data-field data-rooms={rooms.length} data-workers={rooms.reduce((n, r) => n + r.workers.length, 0)}>
      <canvas ref={cvRef} width={472} height={200} onClick={click} />
      <div className="of-labs" ref={labsRef} />
      <div className="of-tag" ref={tagRef}>{tag}</div>
    </div>
  );
}
