# Mothership preview kit (the owner, 2026-12-24: "this project name is "Report", in office view this project will stand
# as a mothership fly above the city", "I want the mothership to design with warhammer 40k inspiration, biggest standard
# of mothership in warhammer 40k universe"). Our own designs in the gothic warship style (armoured prow, cathedral
# spires, buttresses, gun decks); no emblem, name or ship of that universe is copied. Preview only.
# Exec'd into the town preview namespace (needs Mesh, mat, bpy, bmesh, math). Ship space: prow +x, z up, origin mid hull.
import math, bmesh
from mathutils import Matrix, Vector
from contextlib import contextmanager

SMOOTH = {"gold_s", "roof_s", "glow_s", "iron_s", "stone_s", "hull_s", "brass_s", "eng_s"}
# Every helper builds through the current matrix CUR (set by xf), so a part can be made once and stood anywhere, turned.
# (Moving the newest vertices after the fact does not work: bmesh reuses freed slots, so "newest" is not "last".)
CUR = [Matrix.Identity(4)]
def P(v): return tuple(CUR[-1] @ Vector(v))
def cz(m, x, y, z0, z1, r0, r1=None, seg=32):
    r1 = r0 if r1 is None else r1
    if z1 < z0: z0, z1, r0, r1 = z1, z0, r1, r0
    bmesh.ops.create_cone(m.bm, cap_ends=True, segments=seg, radius1=max(r0, 1e-4), radius2=max(r1, 1e-4), depth=z1 - z0, matrix=CUR[-1] @ Matrix.Translation((x, y, (z0 + z1) / 2)))
def cx(m, x0, x1, y, z, r0, r1=None, seg=32):
    r1 = r0 if r1 is None else r1
    bmesh.ops.create_cone(m.bm, cap_ends=True, segments=seg, radius1=max(r0, 1e-4), radius2=max(r1, 1e-4), depth=abs(x1 - x0),
                          matrix=CUR[-1] @ Matrix.Translation(((x0 + x1) / 2, y, z)) @ Matrix.Rotation(math.radians(90 if x1 > x0 else -90), 4, "Y"))
def cy(m, x, y0, y1, z, r0, r1=None, seg=24):
    r1 = r0 if r1 is None else r1
    bmesh.ops.create_cone(m.bm, cap_ends=True, segments=seg, radius1=max(r0, 1e-4), radius2=max(r1, 1e-4), depth=abs(y1 - y0),
                          matrix=CUR[-1] @ Matrix.Translation((x, (y0 + y1) / 2, z)) @ Matrix.Rotation(math.radians(-90 if y1 > y0 else 90), 4, "X"))
def orb(m, x, y, z, r, sz=1.0, seg=32):
    bmesh.ops.create_uvsphere(m.bm, u_segments=seg, v_segments=seg // 2, radius=r, matrix=CUR[-1] @ Matrix.Translation((x, y, z)) @ Matrix.Diagonal((1, 1, sz, 1)))
def madd(m, verts, faces):
    vs = [m.bm.verts.new(P(v)) for v in verts]
    for f in faces: m.bm.faces.new([vs[i] for i in f])
def bx(m, x0, x1, y0, y1, z0, z1):
    x0, x1, y0, y1, z0, z1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1), min(z0, z1), max(z0, z1)
    madd(m, [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
def hloft(m, secs):
    """Closed rings (x, [(y, z)...]) joined into a skin, both ends capped."""
    rings = [[m.bm.verts.new(P((x, y, z))) for (y, z) in pts] for (x, pts) in secs]
    for a, b in zip(rings, rings[1:]):
        n = len(a)
        for j in range(n): m.bm.faces.new([a[j], a[(j + 1) % n], b[(j + 1) % n], b[j]])
    m.bm.faces.new(rings[0]); m.bm.faces.new(list(reversed(rings[-1])))
def revolve(m, prof, seg=64):
    """A closed shape of revolution round z from a profile [(r, z)...] that starts and ends on the axis."""
    rings = []
    for (r, z) in prof:
        rings.append([m.bm.verts.new(P((0, 0, z)))] if r < 1e-6 else [m.bm.verts.new(P((r * math.cos(2 * math.pi * k / seg), r * math.sin(2 * math.pi * k / seg), z))) for k in range(seg)])
    for a, b in zip(rings, rings[1:]):
        for k in range(seg):
            q = [a[k % len(a)], a[(k + 1) % len(a)], b[(k + 1) % len(b)], b[k % len(b)]]; u = []
            for v in q:
                if v not in u: u.append(v)
            if len(u) >= 3: m.bm.faces.new(u)
def skew(m, x, t, y0, z0, y1, z1, th):
    """A flying buttress arm: a bar t thick in x from (y0, z0) up to (y1, z1), th deep."""
    v = [(x - t, y0, z0), (x + t, y0, z0), (x + t, y1, z1), (x - t, y1, z1), (x - t, y0, z0 + th), (x + t, y0, z0 + th), (x + t, y1, z1 + th), (x - t, y1, z1 + th)]
    madd(m, v, [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
def gable_x(m, x0, x1, hw, z, h):
    madd(m, [(x0, -hw, z), (x1, -hw, z), (x1, hw, z), (x0, hw, z), (x0, 0, z + h), (x1, 0, z + h)], [(0, 1, 5, 4), (2, 3, 4, 5), (3, 0, 4), (1, 2, 5), (0, 3, 2, 1)])

@contextmanager
def xf(S, mtx):  # S is unused, kept for the callers
    """Everything built inside is stood by mtx (turned arms, moved parts)."""
    CUR.append(CUR[-1] @ mtx)
    try: yield
    finally: CUR.pop()
RZd = lambda deg: Matrix.Rotation(math.radians(deg), 4, "Z")
T3 = lambda x, y, z: Matrix.Translation((x, y, z))

def spire(S, x, y, z0, w, hb, hs, d=1, wall="stone", roof="roof_s"):
    """A gothic tower: shaft with corner piers and lit lancets, a gold ledge, four pinnacles, an eight sided spire, a finial. d=-1 hangs."""
    z1 = z0 + d * hb
    bx(S[wall], x - w, x + w, y - w, y + w, z0, z1)
    for sx in (-1, 1):
        for sy in (-1, 1):
            bx(S["trim"], x + sx * w - 0.12 * w, x + sx * w + 0.12 * w, y + sy * w - 0.12 * w, y + sy * w + 0.12 * w, z0, z1 + d * 0.08 * hb)
            cz(S["gold_s"], x + sx * w, y + sy * w, z1 + d * 0.08 * hb, z1 + d * (0.08 * hb + 0.38 * hs), 0.17 * w, 0.0, 8)
    for k in range(2):
        zc0, zc1 = z0 + d * hb * (0.12 + 0.44 * k), z0 + d * hb * (0.46 + 0.44 * k)
        for s in (-1, 1):
            bx(S["win"], x - 0.2 * w, x + 0.2 * w, y + s * w, y + s * (w + 0.012), zc0, zc1); bx(S["win"], x + s * w, x + s * (w + 0.012), y - 0.2 * w, y + 0.2 * w, zc0, zc1)
    bx(S["gold"], x - 1.1 * w, x + 1.1 * w, y - 1.1 * w, y + 1.1 * w, z1, z1 + d * 0.05 * hb)
    cz(S[roof], x, y, z1 + d * 0.05 * hb, z1 + d * (0.05 * hb + hs), 1.02 * w, 0.0, 8)
    zt = z1 + d * (0.05 * hb + hs); orb(S["gold_s"], x, y, zt, 0.09 * w + 0.015, seg=16); cz(S["gold_s"], x, y, zt, zt + d * 0.3 * hs, 0.012 + 0.02 * w, 0.0, 8)

def nave(S, x0, x1, hw, z0, h, hr, bay=0.9, by=None, roof="roof"):
    """A cathedral hall along x: walls, lit lancets per bay, piers with pinnacles, flying buttresses out to by, a steep roof with a gold crest."""
    bx(S["stone"], x0, x1, -hw, hw, z0, z0 + h); gable_x(S[roof], x0 - 0.05, x1 + 0.05, hw + 0.06, z0 + h, hr)
    bx(S["gold"], x0, x1, -0.03, 0.03, z0 + h + hr - 0.02, z0 + h + hr + 0.05); bx(S["gold"], x0, x1, -hw - 0.07, hw + 0.07, z0 + h - 0.04, z0 + h + 0.02)
    n = max(2, round((x1 - x0) / bay)); dx = (x1 - x0) / n
    for k in range(n):
        xc = x0 + (k + 0.5) * dx
        for s in (-1, 1):
            bx(S["win"], xc - 0.16 * dx, xc + 0.16 * dx, s * hw, s * (hw + 0.015), z0 + 0.18 * h, z0 + 0.82 * h)
            cz(S["win"], xc, s * (hw + 0.004), z0 + 0.82 * h - 0.001, z0 + 0.82 * h + 0.14 * dx, 0.16 * dx, 0.0, 4)
    for k in range(n + 1):
        xp = x0 + k * dx
        for s in (-1, 1):
            bx(S["trim"], xp - 0.05, xp + 0.05, s * hw, s * (hw + 0.09), z0, z0 + h + 0.06); cz(S["gold_s"], xp, s * (hw + 0.045), z0 + h + 0.06, z0 + h + 0.4, 0.06, 0.0, 8)
            if by:
                bx(S["trim"], xp - 0.06, xp + 0.06, s * (by - 0.08), s * (by + 0.08), z0 - 0.02, z0 + 0.5 * h); cz(S["gold_s"], xp, s * by, z0 + 0.5 * h, z0 + 0.5 * h + 0.42, 0.08, 0.0, 8)
                skew(S["trim"], xp, 0.035, s * by, z0 + 0.36 * h, s * (hw + 0.05), z0 + 0.86 * h, 0.08)
    for xe, sg in ((x0, -1), (x1, 1)):   # a rose window on each end
        cx(S["gold_s"], xe, xe + sg * 0.03, 0, z0 + 0.62 * h, 0.36 * hw, seg=32); cx(S["win"], xe + sg * 0.03, xe + sg * 0.045, 0, z0 + 0.62 * h, 0.29 * hw, seg=32)

def turret(S, x, y, z, s, n=3, deg=0, hull="hull2"):
    """A macro cannon turret: drum, armoured house, n barrels, turned deg round z (0 = fires to the prow)."""
    with xf(S, T3(x, y, z) @ RZd(deg)):
        cz(S["iron_s"], 0, 0, 0, 0.22 * s, 0.62 * s, 0.62 * s, 32); bx(S[hull], -0.5 * s, 0.45 * s, -0.5 * s, 0.5 * s, 0.22 * s, 0.62 * s)
        bx(S["gold"], -0.52 * s, 0.47 * s, -0.52 * s, 0.52 * s, 0.6 * s, 0.66 * s)
        for k in range(n):
            yy = (k - (n - 1) / 2) * 0.3 * s
            cx(S["iron_s"], 0.4 * s, 1.75 * s, yy, 0.42 * s, 0.085 * s, 0.07 * s, 16); cx(S["gold_s"], 1.7 * s, 1.86 * s, yy, 0.42 * s, 0.1 * s, 0.1 * s, 16)

def windows(S, x0, x1, ys, z, dz=0.07, step=0.22, w=0.07):
    n = int((x1 - x0) / step)
    for k in range(n):
        xc = x0 + (k + 0.5) * (x1 - x0) / n
        for y in ys: bx(S["win"], xc - w / 2, xc + w / 2, y - 0.012, y + 0.012, z, z + dz)

def engines(S, x, spots, glow="glow_s"):
    """Engine bells at the stern (open to -x), each with a gold lip and a lit core."""
    for (y, z, r) in spots:
        cx(S["eng_s"], x + 0.9 * r, x - 1.5 * r, y, z, 0.72 * r, r, 48); cx(S["gold_s"], x - 1.5 * r, x - 1.62 * r, y, z, 1.06 * r, 1.06 * r, 48)
        cx(S[glow], x - 1.5 * r, x - 1.66 * r, y, z, 0.86 * r, 0.8 * r, 48)
        for k in range(8):
            a = k * math.pi / 4; bx(S["trim"], x - 1.3 * r, x + 0.7 * r, y + 0.95 * r * math.cos(a) - 0.04 * r, y + 0.95 * r * math.cos(a) + 0.04 * r, z + 0.95 * r * math.sin(a) - 0.04 * r, z + 0.95 * r * math.sin(a) + 0.04 * r)

def sstep(a, b, t): t = max(0.0, min(1.0, (t - a) / (b - a))); return t * t * (3 - 2 * t)
def lerp(a, b, t): return a + (b - a) * t
def hull_ring(w, zt, zb, b0, b1, flat=False):
    if flat: right = [(0.55 * w, zb), (0.92 * w, zb + 0.3 * (b0 - zb)), (w, b0), (w, b1), (0.9 * w, zt)]; return right + [(-y, z) for (y, z) in reversed(right)]
    right = [(0.30 * w, zb + 0.10 * (b0 - zb)), (0.82 * w, zb + 0.62 * (b0 - zb)), (w, b0), (w, b1), (0.86 * w, zt)]
    return [(0.0, zb)] + right + [(-y, z) for (y, z) in reversed(right)]

def materials(kind, night):
    e = 1.0 if night else 0.55
    base = {"A": dict(hull="#2c313b", hull2="#434a57", stone="#d9cfba", trim="#8f8672", roof="#23345c", win="#ffd27a", glow="#8fd8ff", banner="#9c1f1f", eng="#3a3d44"),
            "B": dict(hull="#6a7180", hull2="#8a909c", stone="#efe6d2", trim="#b9ad92", roof="#2a4a8c", win="#ffdf9a", glow="#9fe0ff", banner="#2a4a8c", eng="#4a4f58"),
            "F": dict(hull="#252a35", hull2="#3c4350", stone="#ddd3bf", trim="#8f8672", roof="#1f2f58", win="#ffd27a", glow="#8fd8ff", banner="#9c1f1f", eng="#3a3d44"),
            "S": dict(hull="#2c313b", hull2="#434a57", stone="#d9cfba", trim="#8f8672", roof="#23345c", win="#ffd27a", glow="#8fd8ff", banner="#9c1f1f", eng="#3a3d44"),
            "C": dict(hull="#8e2a22", hull2="#6d211c", stone="#3b3734", trim="#2a2826", roof="#4a4440", win="#7fffd4", glow="#ffa04a", banner="#c08a3a", eng="#2e2c2a")}[kind]
    m = lambda n, c, r=0.6, me=0.0, em=None: mat("ms%s-%s" % (kind, n), c, r, me, em)
    mm = {"hull": m("hull", base["hull"], 0.5, 0.55), "hull2": m("hull2", base["hull2"], 0.45, 0.6), "stone": m("stone", base["stone"], 0.75), "trim": m("trim", base["trim"], 0.6, 0.2),
          "roof": m("roof", base["roof"], 0.4, 0.3), "gold": m("gold", "#e0ae3c", 0.28, 0.9), "iron": m("iron", "#2a2c31", 0.4, 0.8), "brass": m("brass", "#c08a3a", 0.3, 0.85),
          "win": m("win", base["win"], 0.3, 0, base["win"]), "glow": m("glow", base["glow"], 0.2, 0, base["glow"]), "banner": m("banner", base["banner"], 0.8), "eng": m("eng", base["eng"], 0.35, 0.8),
          "dark": m("dark", "#15171b", 0.6, 0.3)}
    for k in ("win", "glow"): mm[k].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = (5.0 if k == "glow" else 3.2) * e
    S = {k: Mesh("ms-" + k, v) for k, v in mm.items()}
    for k, src in (("gold_s", "gold"), ("roof_s", "roof"), ("glow_s", "glow"), ("iron_s", "iron"), ("stone_s", "stone"), ("hull_s", "hull2"), ("brass_s", "brass"), ("eng_s", "eng"), ("halo0_s", "gold"), ("halo1_s", "gold"), ("halo2_s", "gold")): S[k] = Mesh("ms-" + k, mm[src])
    return S

# ---------------- A: the dagger battleship ----------------
def ship_A(S):
    L, W = 36.0, 2.6; X = lambda t: -L / 2 + t * L
    wf = lambda t: W * (lerp(0.8, 1.0, sstep(0, 0.14, t)) * lerp(1.0, 0.5, sstep(0.58, 0.86, t)) * lerp(1.0, 0.1, sstep(0.84, 1.0, t)))
    ztf = lambda t: 1.0 + 2.3 * sstep(0.78, 1.0, t); zbf = lambda t: lerp(-1.6, -2.1, sstep(0, 0.2, t)) - 1.4 * sstep(0.66, 0.9, t) + 2.6 * sstep(0.9, 1.0, t) ** 1.5
    N = 120; secs = [(X(k / N), hull_ring(wf(k / N), ztf(k / N), zbf(k / N), -0.55, ztf(k / N) - 0.45)) for k in range(N + 1)]
    hloft(S["hull"], secs)
    for k in range(N):                                             # armour belt: gold rails, ribs, three gun decks
        t = (k + 0.5) / N; x0, x1 = X(k / N), X((k + 1) / N); w = min(wf(k / N), wf((k + 1) / N)); zt = ztf(t)
        for s in (-1, 1):
            bx(S["gold"], x0, x1, s * (w - 0.03), s * (w + 0.05), zt - 0.47, zt - 0.4); bx(S["gold"], x0, x1, s * (w - 0.03), s * (w + 0.04), -0.6, -0.54)
            if k % 3 == 0: bx(S["hull2"], x0, x0 + 0.1, s * (w - 0.04), s * (w + 0.07), -0.62, zt - 0.38)
            if 0.05 < t < 0.78 and k % 3 != 0:
                xc = (x0 + x1) / 2
                for zg in (-0.36, -0.1, 0.16):
                    bx(S["dark"], xc - 0.09, xc + 0.09, s * (w - 0.02), s * (w + 0.025), zg - 0.07, zg + 0.07); cy(S["iron_s"], xc, s * w, s * (w + 0.3), zg, 0.035, 0.03, 12)
                bx(S["win"], xc - 0.1, xc - 0.04, s * (w - 0.01), s * (w + 0.012), 0.34, 0.4); bx(S["win"], xc + 0.04, xc + 0.1, s * (w - 0.01), s * (w + 0.012), 0.34, 0.4)
            if 0.1 < t < 0.68: bx(S["glow"], x0 + 0.05, x1 - 0.05, s * (0.82 * w + 0.1), s * (0.82 * w + 0.16), -1.18, -1.1)   # the lit hangar line under the belt
    # the armoured prow: the hull itself rises into a tall plough blade; a gold crest plate down its back, gold cheek
    # plates, a sun disc on each cheek
    T0 = 0.775; n = 40
    hloft(S["gold"], [(X(t), [(-0.9 * wf(t) - 0.03, ztf(t) - 0.03), (0.9 * wf(t) + 0.03, ztf(t) - 0.03), (0.9 * wf(t) + 0.03, ztf(t) + 0.09), (0, ztf(t) + 0.16), (-0.9 * wf(t) - 0.03, ztf(t) + 0.09)]) for t in [lerp(T0, 1.0, i / n) for i in range(n + 1)]])
    hloft(S["gold"], [(X(t), [(-wf(t) * 0.33 - 0.04, zbf(t) - 0.05), (wf(t) * 0.33 + 0.04, zbf(t) - 0.05), (wf(t) * 0.36 + 0.04, zbf(t) + 0.16), (-wf(t) * 0.36 - 0.04, zbf(t) + 0.16)]) for t in [lerp(0.7, 1.0, i / n) for i in range(n + 1)]])
    for s in (-1, 1):
        for (ta, tb, za, zb_) in ((0.8, 0.9, -0.4, 0.3), (0.905, 0.955, -0.3, 0.9), (0.96, 0.995, 0.2, 1.8)):   # cheek armour plates, stepped back toward the stem
            pts = [lerp(ta, tb, i / 10) for i in range(11)]
            m = S["hull2"]; a = [m.bm.verts.new((X(t), s * (wf(t) + 0.05), zbf(t) * 0.5 + za)) for t in pts]; b = [m.bm.verts.new((X(t), s * (wf(t) + 0.05), ztf(t) - 0.55 + zb_ * 0.0)) for t in pts]
            a2 = [m.bm.verts.new((X(t), s * (wf(t) - 0.02), zbf(t) * 0.5 + za)) for t in pts]; b2 = [m.bm.verts.new((X(t), s * (wf(t) - 0.02), ztf(t) - 0.55)) for t in pts]
            for i in range(10):
                m.bm.faces.new([a[i], a[i + 1], b[i + 1], b[i]]); m.bm.faces.new([a2[i], b2[i], b2[i + 1], a2[i + 1]]); m.bm.faces.new([b[i], b[i + 1], b2[i + 1], b2[i]]); m.bm.faces.new([a[i], a2[i], a2[i + 1], a[i + 1]])
            m.bm.faces.new([a[0], b[0], b2[0], a2[0]]); m.bm.faces.new([a[10], a2[10], b2[10], b[10]])
        xd = X(0.85); wd = wf(0.85)
        cy(S["gold_s"], xd, s * (wd - 0.05), s * (wd + 0.12), -0.45, 1.15, 1.15, 64); cy(S["dark"], xd, s * (wd + 0.12), s * (wd + 0.14), -0.45, 0.95, 0.95, 64); cy(S["gold_s"], xd, s * (wd + 0.14), s * (wd + 0.2), -0.45, 0.42, 0.26, 32)
        for k in range(16):
            with xf(S, T3(xd, s * (wd + 0.14), -0.45) @ Matrix.Rotation(k * math.pi / 8, 4, "Y")): bx(S["gold"], -0.025, 0.025, 0, s * 0.03, 0.42, 0.95)
    # the deck city: two tiers, the long cathedral, the citadel with twin spires and a dome, towers down both sides
    bx(S["hull2"], -15.2, 3.8, -1.8, 1.8, 1.0, 1.62); bx(S["gold"], -15.3, 3.9, -1.86, 1.86, 1.6, 1.66); windows(S, -15.0, 3.6, (-1.8, 1.8), 1.14, 0.06, 0.16, 0.05); windows(S, -15.0, 3.6, (-1.8, 1.8), 1.3, 0.06, 0.16, 0.05); windows(S, -15.0, 3.6, (-1.8, 1.8), 1.46, 0.06, 0.16, 0.05)
    bx(S["stone"], -13.6, 2.2, -1.3, 1.3, 1.66, 2.3); bx(S["gold"], -13.7, 2.3, -1.35, 1.35, 2.28, 2.34); windows(S, -13.4, 2.0, (-1.3, 1.3), 1.8, 0.3, 0.22, 0.07)
    nave(S, -9.2, 1.4, 0.72, 2.34, 1.25, 0.85, 0.62, by=1.22)
    bx(S["stone"], -14.0, -9.8, -1.45, 1.45, 2.3, 5.0); bx(S["gold"], -14.1, -9.7, -1.5, 1.5, 4.98, 5.08); bx(S["gold"], -14.05, -9.75, -1.48, 1.48, 3.36, 3.44)
    windows(S, -13.8, -10.0, (-1.45, 1.45), 2.55, 0.6, 0.3, 0.09); windows(S, -13.8, -10.0, (-1.45, 1.45), 3.65, 1.05, 0.3, 0.09)
    for s in (-1, 1):
        for x in (-13.95, -9.85): bx(S["trim"], x - 0.08, x + 0.08, s * 1.45 - 0.08, s * 1.45 + 0.08, 2.3, 5.2)
    cx(S["gold_s"], -9.8, -9.74, 0, 3.95, 0.8, seg=64); cx(S["win"], -9.74, -9.72, 0, 3.95, 0.66, seg=64)
    for k in range(8):
        with xf(S, T3(-9.71, 0, 3.95) @ Matrix.Rotation(k * math.pi / 8, 4, "X")): bx(S["gold"], -0.01, 0.012, -0.66, 0.66, -0.02, 0.02)
    cz(S["stone_s"], -11.9, 0, 5.08, 5.6, 1.15, 1.15, 64); cz(S["gold_s"], -11.9, 0, 5.56, 5.64, 1.2, 1.2, 64); orb(S["gold_s"], -11.9, 0, 5.6, 1.1, 1.0, 64); cz(S["stone_s"], -11.9, 0, 6.6, 7.0, 0.22, 0.22, 16); cz(S["roof_s"], -11.9, 0, 7.0, 7.9, 0.26, 0.0, 8)
    for k in range(16): a = k * math.pi / 8; bx(S["win"], -11.9 + 1.15 * math.cos(a) - 0.04, -11.9 + 1.15 * math.cos(a) + 0.04, 1.15 * math.sin(a) - 0.04, 1.15 * math.sin(a) + 0.04, 5.2, 5.48)
    for s in (-1, 1): spire(S, -10.25, s * 1.0, 5.08, 0.42, 2.0, 2.8); spire(S, -13.5, s * 1.0, 5.08, 0.34, 1.2, 1.8)
    for (x, hb, hs, w) in ((-7.2, 2.3, 2.5, 0.36), (-3.9, 2.0, 2.2, 0.33), (-0.6, 1.7, 1.9, 0.3)): spire(S, x, 0, 3.6, w, hb, hs)
    for k in range(10):
        for s in (-1, 1): spire(S, -14.6 + k * 1.96, s * 1.58, 1.66, 0.15, 0.6, 0.78)
    for s in (-1, 1):
        for x in (-12.9, -11.9, -10.9): bx(S["banner"], x - 0.24, x + 0.24, s * 1.46, s * 1.475, 3.6, 4.7); bx(S["gold"], x - 0.26, x + 0.26, s * 1.46, s * 1.48, 4.66, 4.72)
    # guns on the fore deck and the shoulders
    for (x, s) in ((5.3, 1.15), (7.7, 0.95), (9.7, 0.78)): turret(S, x, 0, 0.98, s)
    for s in (-1, 1):
        for x in (2.9, 0.9, -1.1): turret(S, x, s * 1.56, 1.66, 0.36, 2, 90 * s)
        turret(S, -16.4, s * 1.1, 0.98, 0.5, 2, 90 * s)
    # the keel: a fin with hanging spires
    hloft(S["hull2"], [(x, [(-w, -1.7), (w, -1.7), (w * 0.5, zb), (-w * 0.5, zb)]) for (x, w, zb) in ((-11, 0.2, -2.3), (-8, 0.42, -3.3), (3, 0.42, -3.3), (6, 0.2, -3.0))])
    for (x, h) in ((-7.0, 1.4), (-2.5, 1.9), (2.0, 1.2)): spire(S, x, 0, -3.3, 0.24, 0.5, h, d=-1, wall="hull2")
    # the stern: one great bell and four round it
    bx(S["hull2"], -19.3, -17.4, -2.15, 2.15, -1.75, 1.0); bx(S["gold"], -19.36, -19.2, -2.2, 2.2, -1.8, 1.05); bx(S["gold"], -17.6, -17.45, -2.2, 2.2, -1.8, 1.05)
    engines(S, -18.9, [(0, -0.35, 1.0), (-1.5, 0.45, 0.44), (1.5, 0.45, 0.44), (-1.5, -1.2, 0.44), (1.5, -1.2, 0.44)])
    return {"length": 39.0, "glow": [(-21.0, 0, -0.35)], "top": 9.6, "bottom": 5.2, "frame": 47.0, "lift": 1.2}

# ---------------- B: the star fortress ----------------
def ship_B(S):
    revolve(S["hull"], [(0, -1.3), (6.4, -1.15), (8.8, -0.45), (9.3, -0.1), (9.3, 0.55), (8.7, 0.95), (0, 0.95)], 96)
    revolve(S["gold_s"], [(0, 0.5), (9.36, 0.5), (9.36, 0.6), (0, 0.6)], 96); revolve(S["gold_s"], [(0, -0.16), (9.34, -0.16), (9.34, -0.08), (0, -0.08)], 96)
    revolve(S["stone_s"], [(0, 0.9), (6.6, 0.9), (6.6, 1.7), (0, 1.7)], 96); revolve(S["gold_s"], [(0, 1.66), (6.68, 1.66), (6.68, 1.74), (0, 1.74)], 96)
    revolve(S["stone_s"], [(0, 1.7), (3.3, 1.7), (3.3, 3.0), (0, 3.0)], 64); revolve(S["gold_s"], [(0, 2.96), (3.38, 2.96), (3.38, 3.06), (0, 3.06)], 64)
    for k in range(96):
        a = k * 2 * math.pi / 96
        with xf(S, RZd(math.degrees(a))):
            bx(S["win"], 6.6, 6.615, -0.06, 0.06, 1.08, 1.5)
            if k % 2 == 0: bx(S["dark"], 9.28, 9.33, -0.12, 0.12, 0.1, 0.32); cx(S["iron_s"], 9.3, 9.68, 0, 0.21, 0.045, 0.04, 12)
            if k % 2 == 1: bx(S["win"], 3.3, 3.315, -0.05, 0.05, 1.95, 2.7)
            if k % 4 == 0: bx(S["hull2"], 9.26, 9.38, -0.05, 0.05, -0.12, 0.56)
    for k in range(12):                                            # the rim: twelve bastion towers, a gun between each pair
        with xf(S, RZd(k * 30)): spire(S, 8.55, 0, 0.95, 0.42, 1.5, 2.2)
        with xf(S, RZd(k * 30 + 15)): turret(S, 8.0, 0, 0.95, 0.62, 2)
    for k in range(4):                                             # four cathedrals in a cross, a tower at each outer end
        with xf(S, RZd(k * 90)):
            nave(S, 3.3, 6.4, 0.62, 1.74, 1.15, 0.75, 0.8, by=1.1); spire(S, 6.0, 0, 2.9, 0.3, 1.2, 1.8)
        with xf(S, RZd(k * 90 + 45)):
            spire(S, 4.9, 0, 1.74, 0.36, 1.5, 2.0); bx(S["banner"], 3.31, 3.33, -0.3, 0.3, 2.0, 2.8)
    spire(S, 0, 0, 3.06, 1.25, 3.6, 5.4)                           # the great spire, a dome ring and four more round it
    for k in range(4):
        with xf(S, RZd(k * 90 + 45)): spire(S, 2.2, 0, 3.06, 0.46, 2.0, 2.6); pass
    for k in range(4):
        with xf(S, RZd(k * 90)): orb(S["gold_s"], 2.35, 0, 3.06, 0.62, 1.0, 32)
    # the under side: a stepped keel citadel, hanging spires, a ring of thrusters, three great bells astern
    revolve(S["hull_s"], [(0, -1.2), (6.0, -1.2), (5.2, -2.2), (0, -2.2)], 96); revolve(S["hull"], [(0, -2.2), (3.6, -2.2), (2.6, -3.6), (0, -3.6)], 64)
    revolve(S["glow_s"], [(0, -1.22), (6.1, -1.22), (6.1, -1.3), (0, -1.3)], 96); revolve(S["gold_s"], [(0, -2.16), (3.7, -2.16), (3.7, -2.26), (0, -2.26)], 64)
    spire(S, 0, 0, -3.6, 0.7, 1.0, 3.0, d=-1, wall="hull2")
    for k in range(8):
        with xf(S, RZd(k * 45 + 22.5)):
            spire(S, 2.9, 0, -3.0, 0.22, 0.5, 1.3, d=-1, wall="hull2"); cz(S["eng_s"], 7.2, 0, -1.9, -0.9, 0.62, 0.45, 32); cz(S["glow_s"], 7.2, 0, -1.96, -1.9, 0.5, 0.5, 32); cz(S["gold_s"], 7.2, 0, -1.92, -1.84, 0.66, 0.66, 32)
    bx(S["hull2"], -10.4, -8.6, -2.6, 2.6, -1.0, 0.8); bx(S["gold"], -10.45, -10.3, -2.66, 2.66, -1.06, 0.86)
    engines(S, -10.0, [(0, -0.1, 0.7), (-1.65, -0.1, 0.52), (1.65, -0.1, 0.52)])
    return {"length": 20.5, "glow": [(-11.4, 0, -0.1), (0, 0, -2.6)], "top": 12.4, "bottom": 7.6, "frame": 36.0, "lift": 2.6}

# ---------------- C: the forge ark ----------------
def gear(S, r, th, teeth, key="iron"):
    """A toothed wheel in the x-z plane (axis y), th thick, centred on the origin."""
    cy(S[key + "_s"], 0, -th / 2, th / 2, 0, r, r, 64); cy(S["brass_s"], 0, -th / 2 - 0.04, th / 2 + 0.04, 0, 0.42 * r, 0.42 * r, 48); cy(S["dark"], 0, -th / 2 - 0.06, th / 2 + 0.06, 0, 0.16 * r, 0.16 * r, 24)
    for k in range(teeth):
        with xf(S, Matrix.Rotation(k * 2 * math.pi / teeth, 4, "Y")): bx(S[key], -0.09 * r, 0.09 * r, -th / 2, th / 2, 0.96 * r, 1.16 * r)
    for k in range(6):
        with xf(S, Matrix.Rotation(k * math.pi / 3, 4, "Y")): bx(S["brass"], -0.05 * r, 0.05 * r, -th / 2 - 0.03, th / 2 + 0.03, 0.4 * r, 0.9 * r)
def ship_C(S):
    L, W = 30.0, 3.3; X = lambda t: -L / 2 + t * L
    wf = lambda t: W * lerp(0.9, 1.0, sstep(0, 0.1, t)) * lerp(1.0, 0.55, sstep(0.84, 1.0, t)); zbf = lambda t: -2.5 + 0.9 * sstep(0.86, 1.0, t)
    N = 80; hloft(S["hull"], [(X(k / N), hull_ring(wf(k / N), 0.8, zbf(k / N), -1.0, 0.45, flat=True)) for k in range(N + 1)])
    for k in range(N):
        t = (k + 0.5) / N; x0, x1 = X(k / N), X((k + 1) / N); w = min(wf(k / N), wf((k + 1) / N))
        for s in (-1, 1):
            bx(S["brass"], x0, x1, s * (w - 0.03), s * (w + 0.05), 0.4, 0.48); bx(S["iron"], x0, x1, s * (w - 0.03), s * (w + 0.06), -1.08, -0.96)
            if k % 2 == 0: bx(S["hull2"], x0, x0 + 0.14, s * (w - 0.04), s * (w + 0.08), -1.0, 0.45)
            if k % 2 == 1 and 0.05 < t < 0.9: bx(S["win"], x0 + 0.08, x1 - 0.08, s * (w - 0.01), s * (w + 0.02), -0.1, 0.12); bx(S["dark"], x0 + 0.06, x1 - 0.06, s * (w - 0.02), s * (w + 0.025), -0.62, -0.4); cy(S["iron_s"], (x0 + x1) / 2, s * w, s * (w + 0.4), -0.51, 0.05, 0.045, 12)
    for s in (-1, 1):                                              # pipes down the flanks, two half sunk wheels a side
        for (zz, r) in ((-1.45, 0.16), (-1.8, 0.12)): cx(S["brass_s"], -13.5, 11.5, s * (W * 0.93 + 0.02), zz, r, r, 24)
        for x in range(-12, 12, 3): cy(S["iron_s"], x, s * (W * 0.9), s * (W + 0.18), -1.45, 0.2, 0.2, 24)
        for (x, r) in ((-6.5, 2.5), (5.0, 2.0)):
            with xf(S, T3(x, s * (W + 0.22), -0.4)): gear(S, r, 0.34, 20)
    with xf(S, T3(15.25, 0, -0.5) @ RZd(90)): gear(S, 3.0, 0.5, 24, "iron")          # the cog prow, a lit eye in its hub
    cx(S["glow_s"], 15.5, 15.6, 0, -0.5, 0.42, 0.42, 32)
    # the deck: the stepped forge temple under a standing wheel, six stacks, tanks, two gantry cranes
    bx(S["stone"], -9.5, 1.5, -2.3, 2.3, 0.8, 1.6); bx(S["brass"], -9.6, 1.6, -2.36, 2.36, 1.56, 1.64); windows(S, -9.3, 1.3, (-2.3, 2.3), 1.05, 0.3, 0.3, 0.1)
    bx(S["stone"], -8.3, 0.3, -1.6, 1.6, 1.64, 2.5); bx(S["brass"], -8.4, 0.4, -1.66, 1.66, 2.46, 2.54); windows(S, -8.1, 0.1, (-1.6, 1.6), 1.85, 0.4, 0.34, 0.12)
    bx(S["stone"], -7.0, -1.0, -1.0, 1.0, 2.54, 3.6); bx(S["brass"], -7.1, -0.9, -1.06, 1.06, 3.56, 3.66); windows(S, -6.8, -1.2, (-1.0, 1.0), 2.8, 0.55, 0.4, 0.14)
    with xf(S, T3(-4.0, 0, 5.3)): gear(S, 2.3, 0.3, 20, "brass")
    spire(S, -4.0, 0, 3.66, 0.5, 2.6, 2.4, wall="stone", roof="brass_s")
    for k in range(6):
        x = -12.6 + (k // 2) * 1.5; y = (-1, 1)[k % 2] * 1.5; h = 4.6 - (k // 2) * 0.5
        cz(S["iron_s"], x, y, 0.8, 0.8 + h, 0.5, 0.36, 32); cz(S["brass_s"], x, y, 0.8 + h - 0.12, 0.8 + h + 0.06, 0.42, 0.42, 32); cz(S["glow_s"], x, y, 0.8 + h + 0.06, 0.8 + h + 0.1, 0.33, 0.33, 32)
        for q in (0.3, 0.6): cz(S["brass_s"], x, y, 0.8 + h * q, 0.8 + h * q + 0.08, 0.5 - 0.14 * q + 0.03, 0.5 - 0.14 * q + 0.03, 32)
    for s in (-1, 1):
        for x in (3.4, 7.2):
            cx(S["brass_s"], x, x + 3.0, s * 1.9, 1.55, 0.72, 0.72, 48); orb(S["brass_s"], x, s * 1.9, 1.55, 0.72, 1, 32); orb(S["brass_s"], x + 3.0, s * 1.9, 1.55, 0.72, 1, 32)
            for q in (0.5, 1.5, 2.5): cx(S["iron_s"], x + q - 0.05, x + q + 0.05, s * 1.9, 1.55, 0.76, 0.76, 48)
    for x in (4.9, 9.6):
        for s in (-1, 1): bx(S["iron"], x - 0.12, x + 0.12, s * 2.9, s * 3.1, 0.8, 3.4)
        bx(S["iron"], x - 0.16, x + 0.16, -3.2, 3.2, 3.4, 3.7); bx(S["brass"], x - 0.2, x + 0.2, -0.4, 0.4, 3.1, 3.4); cz(S["iron_s"], x, 0, 2.3, 3.1, 0.03, 0.03, 8); bx(S["glow"], x - 0.12, x + 0.12, -0.12, 0.12, 2.1, 2.3)
    turret(S, 12.4, 0, 0.8, 1.0, 2, hull="hull2")
    for s in (-1, 1): turret(S, 0.2, s * 2.7, 0.8, 0.55, 2, 90 * s, hull="hull2"); turret(S, -11, s * 2.7, 0.8, 0.55, 2, 90 * s, hull="hull2")
    for (x, h) in ((-7, 1.5), (-1, 2.0), (6, 1.3)): spire(S, x, 0, -2.5, 0.3, 0.5, h, d=-1, wall="hull2", roof="brass_s")
    bx(S["hull2"], -16.2, -14.6, -2.9, 2.9, -2.1, 0.7); bx(S["brass"], -16.25, -16.1, -2.96, 2.96, -2.16, 0.76)
    engines(S, -15.8, [(-1.9, 0.0, 0.56), (0, 0.0, 0.56), (1.9, 0.0, 0.56), (-1.9, -1.4, 0.56), (0, -1.4, 0.56), (1.9, -1.4, 0.56)])
    return {"length": 33.5, "glow": [(-17.2, 0, -0.7)], "top": 7.8, "bottom": 4.6, "frame": 41.0, "lift": 1.4}

def htorus(m, R, r, seg=96, rseg=12):
    """A ring round z at the origin of the current matrix."""
    vs = [[m.bm.verts.new(P(((R + r * math.cos(2 * math.pi * j / rseg)) * math.cos(2 * math.pi * i / seg), (R + r * math.cos(2 * math.pi * j / rseg)) * math.sin(2 * math.pi * i / seg), r * math.sin(2 * math.pi * j / rseg)))) for j in range(rseg)] for i in range(seg)]
    for i in range(seg):
        for j in range(rseg): m.bm.faces.new([vs[i][j], vs[(i + 1) % seg][j], vs[(i + 1) % seg][(j + 1) % rseg], vs[i][(j + 1) % rseg]])

# ---------------- S: the Sword (the owner, 2026-12-24: "I want the mothership is a 3D like the city, not this half ass
# 2D, redo it and show me again, make a unique ship"). Designed from above, the way the town camera sees it: a great
# sword laid over the city. Blade = the hull with the cathedral on its back, crossguard = two swept wings with a bastion
# tower at each tip, pommel = a round citadel under a gold dome, three astrolabe rings turning round it (the town globe's
# rings, grown huge), a lantern under the keel that looks down on the town. ----------------
DOME = (-15.0, 0.0, 5.2)
def ship_S(S):
    L, W = 40.0, 2.5; X = lambda t: -L / 2 + t * L
    wf = lambda t: W * (lerp(0.86, 1.0, sstep(0, 0.2, t)) * lerp(1.0, 0.5, sstep(0.55, 0.86, t)) * lerp(1.0, 0.1, sstep(0.84, 1.0, t)))
    ztf = lambda t: 1.0 + 2.4 * sstep(0.8, 1.0, t); zbf = lambda t: lerp(-1.7, -2.2, sstep(0, 0.2, t)) - 1.4 * sstep(0.68, 0.9, t) + 2.7 * sstep(0.9, 1.0, t) ** 1.5
    N = 132; hloft(S["hull"], [(X(k / N), hull_ring(wf(k / N), ztf(k / N), zbf(k / N), -0.55, ztf(k / N) - 0.45)) for k in range(N + 1)])
    for k in range(N):                                             # the armour belt: gold rails, ribs, three gun decks, lit ports
        t = (k + 0.5) / N; x0, x1 = X(k / N), X((k + 1) / N); w = min(wf(k / N), wf((k + 1) / N)); zt = ztf(t)
        for s in (-1, 1):
            bx(S["gold"], x0, x1, s * (w - 0.03), s * (w + 0.05), zt - 0.47, zt - 0.4); bx(S["gold"], x0, x1, s * (w - 0.03), s * (w + 0.04), -0.6, -0.54)
            if k % 3 == 0: bx(S["hull2"], x0, x0 + 0.1, s * (w - 0.04), s * (w + 0.07), -0.62, zt - 0.38)
            if 0.3 < t < 0.8 and k % 3 != 0:
                xc = (x0 + x1) / 2
                for zg in (-0.36, -0.1, 0.16):
                    bx(S["dark"], xc - 0.09, xc + 0.09, s * (w - 0.02), s * (w + 0.025), zg - 0.07, zg + 0.07); cy(S["iron_s"], xc, s * w, s * (w + 0.3), zg, 0.035, 0.03, 12)
                bx(S["win"], xc - 0.1, xc - 0.04, s * (w - 0.01), s * (w + 0.012), 0.34, 0.4); bx(S["win"], xc + 0.04, xc + 0.1, s * (w - 0.01), s * (w + 0.012), 0.34, 0.4)
            if 0.3 < t < 0.7: bx(S["glow"], x0 + 0.05, x1 - 0.05, s * (0.82 * w + 0.1), s * (0.82 * w + 0.16), -1.18, -1.1)
    # the point of the sword: the hull rises into a plough blade, gold down its back and along its keel, a sun on each cheek
    n = 40
    hloft(S["gold"], [(X(t), [(-0.9 * wf(t) - 0.03, ztf(t) - 0.03), (0.9 * wf(t) + 0.03, ztf(t) - 0.03), (0.9 * wf(t) + 0.03, ztf(t) + 0.09), (0, ztf(t) + 0.2), (-0.9 * wf(t) - 0.03, ztf(t) + 0.09)]) for t in [lerp(0.79, 1.0, i / n) for i in range(n + 1)]])
    hloft(S["gold"], [(X(t), [(-wf(t) * 0.33 - 0.04, zbf(t) - 0.05), (wf(t) * 0.33 + 0.04, zbf(t) - 0.05), (wf(t) * 0.36 + 0.04, zbf(t) + 0.16), (-wf(t) * 0.36 - 0.04, zbf(t) + 0.16)]) for t in [lerp(0.7, 1.0, i / n) for i in range(n + 1)]])
    for s in (-1, 1):
        xd = X(0.86); wd = wf(0.86)
        cy(S["gold_s"], xd, s * (wd - 0.05), s * (wd + 0.12), -0.45, 1.15, 1.15, 64); cy(S["dark"], xd, s * (wd + 0.12), s * (wd + 0.14), -0.45, 0.95, 0.95, 64); cy(S["gold_s"], xd, s * (wd + 0.14), s * (wd + 0.2), -0.45, 0.42, 0.26, 32)
        for k in range(16):
            with xf(S, T3(xd, s * (wd + 0.14), -0.45) @ Matrix.Rotation(k * math.pi / 8, 4, "Y")): bx(S["gold"], -0.025, 0.025, 0, s * 0.03, 0.42, 0.95)
    # the blade's back: two tiers, the long cathedral with its buttresses, three great spires, towers down both sides, guns before it
    bx(S["hull2"], -3.2, 10.2, -1.75, 1.75, 1.0, 1.6); bx(S["gold"], -3.3, 10.3, -1.8, 1.8, 1.58, 1.64)
    for zz in (1.14, 1.3, 1.46): windows(S, -3.0, 10.0, (-1.75, 1.75), zz, 0.06, 0.16, 0.05)
    bx(S["stone"], -2.4, 8.6, -1.25, 1.25, 1.64, 2.26); bx(S["gold"], -2.5, 8.7, -1.3, 1.3, 2.24, 2.3); windows(S, -2.2, 8.4, (-1.25, 1.25), 1.78, 0.3, 0.22, 0.07)
    nave(S, -1.6, 7.6, 0.7, 2.3, 1.25, 0.85, 0.62, by=1.18)
    for (x, hb, hs, w) in ((0.2, 2.6, 2.8, 0.38), (3.2, 2.2, 2.4, 0.34), (6.2, 1.8, 2.0, 0.3)): spire(S, x, 0, 3.55, w, hb, hs)
    for k in range(7):
        for s in (-1, 1): spire(S, -2.6 + k * 1.95, s * 1.52, 1.64, 0.15, 0.6, 0.78)
    for (x, sc_) in ((11.6, 1.1), (13.8, 0.9), (15.6, 0.72)): turret(S, x, 0, 0.98, sc_)
    # the crossguard: two wings swept back, thick at the root, a gold leading edge, spires and guns on top, spires hanging
    # under, a bastion tower through each tip (a spire up, a spire down), an engine at each tip
    def wing(s):
        secs = []
        for i in range(13):
            u = i / 12; d = lerp(2.0, 9.6, u); xa = lerp(-10.6, -10.2, u); xb = lerp(-3.4, -7.4, u) - 0.9 * math.sin(u * math.pi); zt = lerp(1.0, 0.55, u); zb = lerp(-1.3, -0.4, u)
            ring = [(xa, zb), (xb - 0.5, zb), (xb, (zt + zb) / 2), (xb - 0.5, zt), (xa, zt)]
            secs.append((d, [(-px if s > 0 else px, pz) for (px, pz) in (ring if s > 0 else ring[::-1])]))
        with xf(S, RZd(90 * s)):
            hloft(S["hull"], secs)
            hloft(S["gold"], [(d, [(q[0] if abs(q[0] - r[2][0]) > 1e-9 else q[0], q[1]) for q in ((r[2][0] + (0.16 if s > 0 else -0.16), r[2][1] - 0.2), (r[2][0] - (0.05 if s > 0 else -0.05), r[2][1] - 0.2 + 0.0), (r[2][0] - (0.05 if s > 0 else -0.05), r[2][1] + 0.2), (r[2][0] + (0.16 if s > 0 else -0.16), r[2][1] + 0.2))]) for (d, r) in secs])
        for i in range(4):
            u = 0.16 + 0.22 * i; d = lerp(2.0, 9.6, u); xm = lerp(-7.0, -8.8, u); zt = lerp(1.0, 0.55, u); zb = lerp(-1.3, -0.4, u)
            spire(S, xm, s * d, zt, 0.26 - 0.03 * i, 0.9 - 0.12 * i, 1.5 - 0.2 * i); spire(S, xm - 0.4, s * d, zb, 0.18, 0.3, 1.1 - 0.15 * i, d=-1, wall="hull2")
            if i < 3: turret(S, xm + 1.1 - 0.35 * i, s * (d + 0.85), lerp(1.0, 0.55, u + 0.1) - 0.03, 0.55, 2, 0)
        for k in range(18):                                        # lit ports along the wing's back edge
            u = (k + 0.5) / 18; d = lerp(2.2, 9.3, u); xa = lerp(-10.6, -10.2, u); bx(S["win"], xa - 0.012, xa + 0.01, s * d - 0.08, s * d + 0.08, -0.05, 0.12)
        ty = s * 9.9
        bx(S["hull2"], -10.4, -7.6, ty - 0.75, ty + 0.75, -0.75, 0.9); bx(S["gold"], -10.45, -7.55, ty - 0.8, ty + 0.8, 0.88, 0.96); bx(S["gold"], -10.45, -7.55, ty - 0.8, ty + 0.8, -0.8, -0.73)
        spire(S, -9.0, ty, 0.96, 0.52, 1.9, 3.0); spire(S, -9.0, ty, -0.8, 0.4, 0.9, 2.2, d=-1, wall="hull2")
        engines(S, -10.3, [(ty, 0.05, 0.5)])
    wing(1); wing(-1)
    # the pommel: a round citadel in three tiers, guns and lancets all round, eight towers, the gold dome, the great spire
    dx, dy, dz = DOME
    with xf(S, T3(dx, 0, 0)):
        revolve(S["hull_s"], [(0, -2.3), (2.6, -2.3), (3.9, -0.9), (4.0, -0.5), (4.0, 1.2), (3.8, 1.5), (0, 1.5)], 96)
        for (r, z) in ((4.04, 1.14), (4.04, -0.56)): revolve(S["gold_s"], [(0, z), (r, z), (r, z + 0.08), (0, z + 0.08)], 96)
        revolve(S["stone_s"], [(0, 1.5), (3.1, 1.5), (3.1, 2.9), (0, 2.9)], 96); revolve(S["gold_s"], [(0, 2.86), (3.18, 2.86), (3.18, 2.96), (0, 2.96)], 96)
        revolve(S["stone_s"], [(0, 2.9), (2.2, 2.9), (2.2, 4.2), (0, 4.2)], 64); revolve(S["gold_s"], [(0, 4.16), (2.28, 4.16), (2.28, 4.28), (0, 4.28)], 64)
        for k in range(72):
            with xf(S, RZd(k * 5)):
                if k % 2 == 0: bx(S["win"], 3.1, 3.115, -0.07, 0.07, 1.75, 2.6)
                else: bx(S["dark"], 3.98, 4.03, -0.1, 0.1, 0.1, 0.32); cx(S["iron_s"], 4.0, 4.36, 0, 0.21, 0.045, 0.04, 12); bx(S["win"], 4.0, 4.014, -0.05, 0.05, 0.62, 0.72)
                if k % 3 == 0: bx(S["win"], 2.2, 2.215, -0.06, 0.06, 3.1, 3.9); bx(S["hull2"], 3.98, 4.08, -0.05, 0.05, -0.5, 1.2)
        for k in range(8):
            with xf(S, RZd(k * 45 + 22.5)): spire(S, 3.45, 0, 1.5, 0.3, 1.3, 1.9); spire(S, 2.6, 0, 2.96, 0.2, 0.7, 1.1)
        orb(S["gold_s"], 0, 0, 4.28, 1.95, 0.95, 64)
        for k in range(16):
            with xf(S, RZd(k * 22.5)): bx(S["trim"], 1.9, 1.99, -0.03, 0.03, 4.28, 4.34)
        cz(S["stone_s"], 0, 0, 6.05, 6.6, 0.42, 0.42, 24); cz(S["gold_s"], 0, 0, 6.6, 6.68, 0.5, 0.5, 24); spire(S, 0, 0, 6.68, 0.34, 1.2, 3.2)
        revolve(S["hull_s"], [(0, -2.3), (2.5, -2.3), (1.6, -3.4), (0, -3.4)], 64); spire(S, 0, 0, -3.4, 0.5, 0.8, 2.4, d=-1, wall="hull2")
        for k in range(6):
            with xf(S, RZd(k * 60 + 30)): spire(S, 1.8, 0, -3.0, 0.16, 0.3, 0.9, d=-1, wall="hull2")
    bx(S["hull2"], -20.6, -18.4, -1.9, 1.9, -1.6, 0.9); bx(S["gold"], -20.66, -20.5, -1.95, 1.95, -1.65, 0.95)
    engines(S, -20.2, [(0, -0.35, 1.0), (-1.2, 0.5, 0.36), (1.2, 0.5, 0.36), (-1.2, -1.2, 0.36), (1.2, -1.2, 0.36)])
    # the astrolabe: three gold rings, each in its own mesh so the engine can turn it round the dome
    for k, (R, r) in enumerate(((5.3, 0.11), (6.0, 0.1), (6.7, 0.09))):
        htorus(S["halo%d_s" % k], R, r, 128, 12)
        for q in range(12):
            with xf(S, RZd(q * 30)): bx(S["halo%d_s" % k], R - 0.16, R + 0.16, -0.05, 0.05, -r - 0.05, r + 0.05)
        with xf(S, RZd(40 * k)): orb(S["halo%d_s" % k], R, 0, 0, 0.3, 1.0, 24)
    # the keel: a fin, hanging spires, the lantern in its gold cage
    hloft(S["hull2"], [(x, [(-w, -1.7), (w, -1.7), (w * 0.5, zb), (-w * 0.5, zb)]) for (x, w, zb) in ((-3, 0.2, -2.4), (0, 0.45, -3.4), (9, 0.45, -3.4), (12, 0.2, -3.2))])
    for (x, h) in ((0.5, 1.3), (8.5, 1.3)): spire(S, x, 0, -3.4, 0.24, 0.5, h, d=-1, wall="hull2")
    with xf(S, T3(4.5, 0, -3.4)):
        cz(S["gold_s"], 0, 0, -0.5, 0, 0.3, 0.6, 32); orb(S["glow_s"], 0, 0, -1.25, 0.72, 1.0, 48)
        for q in range(4):
            with xf(S, T3(0, 0, -1.25) @ Matrix.Rotation(math.pi / 2, 4, "X") @ Matrix.Rotation(q * math.pi / 4, 4, "Y")): htorus(S["gold_s"], 0.8, 0.035, 64, 8)
        with xf(S, T3(0, 0, -1.25)): htorus(S["gold_s"], 0.8, 0.045, 64, 8)
        cz(S["gold_s"], 0, 0, -2.5, -2.05, 0.0, 0.14, 12)
    return {"length": 41.6, "glow": [(-22.3, 0, -0.35), (4.5, 0, -4.65)], "top": 11.2, "bottom": 6.0, "frame": 50.0, "lift": 1.6, "halo": [(0.35, 0.0), (-0.3, 0.5), (0.12, -0.6)]}

# ---------------- F: the Flagship (the owner, 2026-12-24: "make another design with gloriana class battleship or
# retribution class battleship, or take the design of the emperor flag battleship and do something similar, with the
# ship fly higher"). Our own ship in the look of those great battleships: a very long armoured hull, a tall gold wedge
# prow with a ram, stepped broadside gun decks, a spine of lance turrets, a cathedral district amidships, a stepped
# bridge citadel with twin spires at the stern, a flared engine block with seven bells and four stern vanes. No part of
# a named ship is copied and no emblem of that universe is used. ----------------
def ship_F(S):
    L, W = 52.0, 2.9; X = lambda t: -L / 2 + t * L
    wf = lambda t: W * (lerp(0.92, 1.0, sstep(0, 0.12, t)) * lerp(1.0, 0.56, sstep(0.6, 0.86, t)) * lerp(1.0, 0.1, sstep(0.86, 1.0, t)))
    ztf = lambda t: 1.0 + 3.4 * sstep(0.82, 1.0, t); zbf = lambda t: lerp(-2.0, -2.5, sstep(0, 0.2, t)) - 1.9 * sstep(0.7, 0.9, t) + 3.4 * sstep(0.9, 1.0, t) ** 1.5
    N = 156; hloft(S["hull"], [(X(k / N), hull_ring(wf(k / N), ztf(k / N), zbf(k / N), -0.7, ztf(k / N) - 0.45)) for k in range(N + 1)])
    for k in range(N):                                             # the armour belt and the two stepped gun decks that stand out of it
        t = (k + 0.5) / N; x0, x1 = X(k / N), X((k + 1) / N); w = min(wf(k / N), wf((k + 1) / N)); zt = ztf(t); xc = (x0 + x1) / 2
        for s in (-1, 1):
            bx(S["gold"], x0, x1, s * (w - 0.03), s * (w + 0.05), zt - 0.47, zt - 0.4); bx(S["gold"], x0, x1, s * (w - 0.03), s * (w + 0.04), -0.76, -0.69)
            if k % 3 == 0: bx(S["hull2"], x0, x0 + 0.1, s * (w - 0.04), s * (w + 0.07), -0.78, zt - 0.38)
            if 0.16 < t < 0.74:
                bx(S["hull2"], x0, x1, s * (w - 0.05), s * (w + 0.55), -0.62, 0.02); bx(S["gold"], x0, x1, s * (w + 0.5), s * (w + 0.6), -0.02, 0.05)
                bx(S["hull2"], x0, x1, s * (w - 0.05), s * (w + 0.3), 0.05, 0.5); bx(S["gold"], x0, x1, s * (w + 0.25), s * (w + 0.35), 0.48, 0.54)
                if k % 4 == 1:
                    for dxg in (-0.08, 0.08): cy(S["iron_s"], xc + dxg, s * (w + 0.5), s * (w + 1.15), -0.3, 0.06, 0.05, 12)
                    bx(S["dark"], xc - 0.22, xc + 0.22, s * (w + 0.5), s * (w + 0.57), -0.46, -0.14)
                if k % 4 == 3: cy(S["iron_s"], xc, s * (w + 0.28), s * (w + 0.7), 0.27, 0.045, 0.04, 12); bx(S["dark"], xc - 0.12, xc + 0.12, s * (w + 0.28), s * (w + 0.33), 0.17, 0.37)
                if k % 2 == 0: bx(S["win"], xc - 0.05, xc + 0.05, s * (w + 0.55), s * (w + 0.562), -0.6, -0.52); bx(S["win"], xc - 0.05, xc + 0.05, s * (w + 0.3), s * (w + 0.312), 0.07, 0.13)
            elif 0.05 < t < 0.84 and k % 3 != 0:
                for zg in (-0.42, -0.14, 0.14): bx(S["dark"], xc - 0.09, xc + 0.09, s * (w - 0.02), s * (w + 0.025), zg - 0.07, zg + 0.07); cy(S["iron_s"], xc, s * w, s * (w + 0.3), zg, 0.035, 0.03, 12)
            if 0.12 < t < 0.7: bx(S["glow"], x0 + 0.05, x1 - 0.05, s * (0.82 * w + 0.1), s * (0.82 * w + 0.16), -1.36, -1.28)
    # the prow: the hull rises into a tall wedge, gold over its back, along its keel and up its stem; a ram; a sun on each cheek
    n = 48
    hloft(S["gold"], [(X(t), [(-0.9 * wf(t) - 0.04, ztf(t) - 0.03), (0.9 * wf(t) + 0.04, ztf(t) - 0.03), (0.9 * wf(t) + 0.04, ztf(t) + 0.1), (0, ztf(t) + 0.26), (-0.9 * wf(t) - 0.04, ztf(t) + 0.1)]) for t in [lerp(0.8, 1.0, i / n) for i in range(n + 1)]])
    hloft(S["gold"], [(X(t), [(-wf(t) * 0.33 - 0.05, zbf(t) - 0.06), (wf(t) * 0.33 + 0.05, zbf(t) - 0.06), (wf(t) * 0.36 + 0.05, zbf(t) + 0.2), (-wf(t) * 0.36 - 0.05, zbf(t) + 0.2)]) for t in [lerp(0.68, 1.0, i / n) for i in range(n + 1)]])
    bx(S["gold"], 25.85, 26.1, -0.34, 0.34, zbf(1.0) - 0.05, ztf(1.0) + 0.25); cx(S["gold_s"], 26.0, 28.6, 0, 0.9, 0.42, 0.0, 16); cx(S["iron_s"], 25.6, 26.2, 0, 0.9, 0.55, 0.5, 16)
    for s in (-1, 1):
        xd = X(0.875); wd = wf(0.875)
        cy(S["gold_s"], xd, s * (wd - 0.05), s * (wd + 0.14), -0.5, 1.5, 1.5, 64); cy(S["dark"], xd, s * (wd + 0.14), s * (wd + 0.16), -0.5, 1.26, 1.26, 64); cy(S["gold_s"], xd, s * (wd + 0.16), s * (wd + 0.24), -0.5, 0.55, 0.32, 32)
        for k in range(16):
            with xf(S, T3(xd, s * (wd + 0.16), -0.5) @ Matrix.Rotation(k * math.pi / 8, 4, "Y")): bx(S["gold"], -0.03, 0.03, 0, s * 0.03, 0.55, 1.26)
        for (tt, zz) in ((0.93, 0.6), (0.955, 1.3)): cy(S["dark"], X(tt), s * (wf(tt) - 0.02), s * (wf(tt) + 0.05), zz, 0.2, 0.2, 24); cy(S["glow_s"], X(tt), s * (wf(tt) + 0.05), s * (wf(tt) + 0.07), zz, 0.13, 0.13, 24)
    # the spine: a long armoured tier, three great lance turrets before the cathedral, the cathedral district amidships
    bx(S["hull2"], -11.0, 16.5, -1.9, 1.9, 1.0, 1.7); bx(S["gold"], -11.1, 16.6, -1.96, 1.96, 1.68, 1.75)
    for zz in (1.14, 1.32, 1.5): windows(S, -10.8, 16.3, (-1.9, 1.9), zz, 0.06, 0.16, 0.05)
    for (x, sc_) in ((14.6, 1.25), (11.6, 1.25), (8.6, 1.25)): turret(S, x, 0, 1.73, sc_, 2)
    for (x, sc_) in ((18.6, 0.95), (20.8, 0.75)): turret(S, x, 0, 0.98, sc_)
    bx(S["stone"], -10.2, 6.6, -1.35, 1.35, 1.75, 2.4); bx(S["gold"], -10.3, 6.7, -1.4, 1.4, 2.38, 2.44); windows(S, -10.0, 6.4, (-1.35, 1.35), 1.9, 0.3, 0.22, 0.07)
    nave(S, -9.4, 5.6, 0.75, 2.44, 1.3, 0.9, 0.62, by=1.25)
    for (x, hb, hs, w) in ((-7.6, 1.9, 2.2, 0.3), (-3.4, 2.5, 2.9, 0.36), (0.8, 2.1, 2.4, 0.32), (4.4, 1.7, 2.0, 0.28)): spire(S, x, 0, 3.74, w, hb, hs)
    for k in range(13):
        for s in (-1, 1): spire(S, -10.4 + k * 2.2, s * 1.66, 1.75, 0.15, 0.6, 0.8)
    for s in (-1, 1):
        for x in (-8.5, -4.0, 0.5, 5.0): turret(S, x + 1.1, s * 1.62, 1.75, 0.34, 2, 90 * s)
    # the bridge citadel at the stern: four stepped tiers, great lit windows, buttress fins, twin spires, a gold dome, banners
    for (xa, xb, hw, za, zb) in ((-22.6, -11.4, 2.5, 1.0, 2.6), (-21.6, -12.6, 2.0, 2.6, 4.4), (-20.6, -13.8, 1.5, 4.4, 6.6), (-19.4, -15.4, 1.05, 6.6, 9.6)):
        bx(S["stone"], xa, xb, -hw, hw, za, zb); bx(S["gold"], xa - 0.08, xb + 0.08, -hw - 0.06, hw + 0.06, zb - 0.04, zb + 0.07); bx(S["trim"], xa - 0.04, xb + 0.04, -hw - 0.03, hw + 0.03, za, za + 0.14)
        h = zb - za; windows(S, xa + 0.25, xb - 0.25, (-hw, hw), za + 0.28 * h, 0.5 * h, 0.34, 0.1)
        nw = max(2, int(hw / 0.22))
        for q in range(nw):
            yy = -hw + (q + 0.5) * 2 * hw / nw
            for (xe, d) in ((xb, 1), (xa, -1)): bx(S["win"], xe, xe + d * 0.014, yy - 0.05, yy + 0.05, za + 0.28 * h, za + 0.78 * h)
        for s in (-1, 1):
            for q in range(int((xb - xa) / 1.5) + 1):
                xq = xa + 0.2 + q * (xb - xa - 0.4) / max(1, int((xb - xa) / 1.5)); bx(S["trim"], xq - 0.07, xq + 0.07, s * hw, s * (hw + 0.12), za, zb + 0.05); cz(S["gold_s"], xq, s * (hw + 0.06), zb + 0.05, zb + 0.5, 0.07, 0.0, 8)
    cx(S["gold_s"], -15.4, -15.32, 0, 8.3, 0.8, seg=64); cx(S["win"], -15.32, -15.3, 0, 8.3, 0.66, seg=64)
    for k in range(8):
        with xf(S, T3(-15.29, 0, 8.3) @ Matrix.Rotation(k * math.pi / 8, 4, "X")): bx(S["gold"], -0.01, 0.012, -0.66, 0.66, -0.02, 0.02)
    for s in (-1, 1):
        spire(S, -15.9, s * 1.0, 9.67, 0.36, 2.2, 3.4); spire(S, -18.9, s * 1.0, 9.67, 0.28, 1.3, 2.0); spire(S, -13.0, s * 1.75, 4.47, 0.26, 1.2, 1.8); spire(S, -21.0, s * 1.75, 4.47, 0.26, 1.2, 1.8)
        spire(S, -12.0, s * 2.2, 2.67, 0.24, 1.0, 1.5); spire(S, -22.0, s * 2.2, 2.67, 0.24, 1.0, 1.5)
        for x in (-19.2, -17.4, -15.6): bx(S["banner"], x - 0.3, x + 0.3, s * 1.51, s * 1.525, 4.9, 6.2); bx(S["gold"], x - 0.33, x + 0.33, s * 1.51, s * 1.53, 6.16, 6.23)
    cz(S["stone_s"], -17.4, 0, 9.67, 10.2, 0.95, 0.95, 48); cz(S["gold_s"], -17.4, 0, 10.16, 10.24, 1.0, 1.0, 48); orb(S["gold_s"], -17.4, 0, 10.2, 0.92, 1.0, 48); cz(S["stone_s"], -17.4, 0, 11.05, 11.4, 0.18, 0.18, 16); cz(S["roof_s"], -17.4, 0, 11.4, 12.4, 0.22, 0.0, 8)
    # the keel: a deep fin, a hanging chapel, spires under it
    hloft(S["hull2"], [(x, [(-w, -2.0), (w, -2.0), (w * 0.5, zb), (-w * 0.5, zb)]) for (x, w, zb) in ((-16, 0.25, -2.8), (-12, 0.55, -4.2), (8, 0.55, -4.2), (13, 0.25, -3.8))])
    bx(S["hull2"], -6.5, 1.5, -0.8, 0.8, -5.2, -4.2); bx(S["gold"], -6.6, 1.6, -0.86, 0.86, -5.28, -5.2); windows(S, -6.3, 1.3, (-0.8, 0.8), -4.95, 0.45, 0.3, 0.09)
    for (x, h) in ((-10.5, 1.5), (-2.5, 2.2), (5.5, 1.5)): spire(S, x, 0, -4.2 if abs(x + 2.5) > 1 else -5.28, 0.28, 0.5, h, d=-1, wall="hull2")
    # the stern: a flared engine block, seven bells, four vanes
    hloft(S["hull2"], [(x, [(-hw, zb), (hw, zb), (hw, zt), (-hw, zt)]) for (x, hw, zb, zt) in ((-24.0, 2.7, -2.2, 1.0), (-25.2, 3.3, -2.7, 1.5), (-28.0, 3.5, -2.9, 1.7))])
    for xg in (-25.2, -28.0): bx(S["gold"], xg - 0.08, xg + 0.08, -3.58, 3.58, -2.98, 1.78)
    noz = [(0, -0.6, 1.3)] + [(1.25 * 1.75 * math.cos(math.radians(a)), -0.6 + 1.25 * 1.55 * math.sin(math.radians(a)), 0.62) for a in (0, 60, 120, 180, 240, 300)]
    engines(S, -27.4, noz)
    for (sy, sz) in ((0, 1), (0, -1)):
        hloft(S["hull2"], [(x, [(-0.12, zc - 0.02), (0.12, zc - 0.02), (0.05, zc + sz * hh), (-0.05, zc + sz * hh)]) for (x, zc, hh) in ((-28.2, 1.7 if sz > 0 else -2.9, 3.2), (-25.4, 1.5 if sz > 0 else -2.7, 2.4), (-22.8, 1.0 if sz > 0 else -2.2, 0.2))])
    for s in (-1, 1):
        with xf(S, RZd(90 * s)):
            hloft(S["hull2"], [(d, [((-xa if s > 0 else xa), -0.5 - th), ((-xb if s > 0 else xb), -0.5 - th), ((-xb if s > 0 else xb), -0.5 + th), ((-xa if s > 0 else xa), -0.5 + th)][::(1 if s > 0 else -1)]) for (d, xa, xb, th) in ((3.3, -28.2, -23.4, 0.22), (5.2, -28.6, -25.2, 0.14), (7.4, -29.0, -27.4, 0.05))])
        bx(S["gold"], -28.3, -23.5, s * 3.3, s * 3.45, -0.76, -0.24)
    return {"length": 58.3, "glow": [(-29.6, 0, -0.6)], "top": 15.1, "bottom": 7.6, "frame": 66.0, "lift": 2.6, "nozzles": [[-27.4 - 1.6 * r, y, z, 0.84 * r] for (y, z, r) in noz]}

def build_ship(kind, night, loc, turn_deg, shadow=False):
    S = materials(kind, night); info = {"A": ship_A, "B": ship_B, "C": ship_C, "S": ship_S, "F": ship_F}[kind](S)
    root = bpy.data.objects.new("mothership-" + kind, None); bpy.context.scene.collection.objects.link(root); objs = [root]; tris = 0
    for k, m in S.items():
        if not len(m.bm.faces): m.bm.free(); continue
        bmesh.ops.recalc_face_normals(m.bm, faces=m.bm.faces[:]); tris += sum(len(f.verts) - 2 for f in m.bm.faces)
        o = m.done(root); objs.append(o); o.visible_shadow = shadow
        if k.startswith("halo"):
            i = int(k[4]); o.location = DOME; o.rotation_euler = (info["halo"][i][0], info["halo"][i][1], 0); info.setdefault("halo_objs", []).append(o)
        if k in SMOOTH or k.startswith("halo"): o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
        if k.endswith("_s") and k not in ("glow_s",):
            md = o.modifiers.new("ws", "WEIGHTED_NORMAL"); md.keep_sharp = True
            try: o.data.set_sharp_from_angle(angle=math.radians(40))
            except Exception: pass
    root.location = loc; root.rotation_euler = (0, 0, math.radians(turn_deg))
    if night:
        for (gx, gy, gz) in info["glow"]:
            L = bpy.data.lights.new("eng", "POINT"); L.energy = 3000; L.color = (0.55, 0.8, 1.0) if kind != "C" else (1.0, 0.6, 0.3); L.shadow_soft_size = 1.0
            o = bpy.data.objects.new("eng", L); bpy.context.scene.collection.objects.link(o); o.parent = root; o.location = (gx, gy, gz); objs.append(o)
    info["triangles"] = tris
    return objs, info
