# Island props for the bigger Office town (the owner, 2026-12-24: "A. Bigger city", "Draw more thing to the map, current
# one is too empty, and the island need the shape, not this square block"). Things that carry no data, so none has the
# shape of a house (CORE: "I need more space, not more houses, no unused house"): hills and a mountain, lakes, farm
# fields, windmills, wind turbines, a mooring spire for the mothership, a stone circle, sea rocks, sailing boats, hot air
# balloons, sheep, hay bales, beach umbrellas, a pier. Each is one mesh at the origin (z up, ground at z = 0); the page
# places them. Exec'd after ship_kit.py (its helpers: cz, cx, cy, orb, bx, hloft, madd, revolve, xf, T3, RZd, spire2).
import random

PAL = {"tgrass": ("#9ccc78", 0.95, 0), "tgrass2": ("#86bd66", 0.95, 0), "trock": ("#9a9388", 0.9, 0), "trock2": ("#7f786e", 0.9, 0), "tsnow": ("#f4f7fb", 0.6, 0),
       "stone": ("#d9cfba", 0.8, 0), "stone_s": ("#d9cfba", 0.8, 0), "dark": ("#3b3a3a", 0.7, 0), "wood": ("#9a6b3f", 0.8, 0), "wood2": ("#7a5230", 0.8, 0), "white": ("#f6f2e8", 0.7, 0), "white_s": ("#f6f2e8", 0.6, 0),
       "red": ("#c8402f", 0.6, 0), "red_s": ("#c8402f", 0.6, 0), "blue": ("#2f6fc0", 0.6, 0), "blue_s": ("#2f6fc0", 0.6, 0), "yellow": ("#f1c40f", 0.6, 0), "yellow_s": ("#f1c40f", 0.6, 0), "gold_s": ("#e0ae3c", 0.3, 0.9), "iron_s": ("#4a4d55", 0.4, 0.8), "roof_s": ("#5e1d1d", 0.5, 0.2),
       "wheat": ("#e2c15a", 0.9, 0), "wheat2": ("#cfa944", 0.9, 0), "crop": ("#6fae4c", 0.9, 0), "crop2": ("#5b9a3c", 0.9, 0), "lav": ("#9a7fd0", 0.9, 0), "lav2": ("#7f63b8", 0.9, 0), "soil": ("#8a6a4a", 0.95, 0), "hedge": ("#3f7f3a", 0.9, 0),
       "water": ("#3f8fd0", 0.08, 0), "bank": ("#cdbf9a", 0.9, 0), "reed": ("#5f8f3a", 0.9, 0), "lily": ("#4fae5a", 0.8, 0), "pink": ("#f08ab0", 0.7, 0), "wool_s": ("#f4f1ea", 0.95, 0), "face_s": ("#3a3330", 0.8, 0)}
EMIT = {"win": ("#ffd27a", "#ffd27a"), "glow_s": ("#8fd8ff", "#8fd8ff"), "fire_s": ("#ffb040", "#ffa030")}
NORECALC = {"tgrass", "tgrass2", "trock", "trock2", "tsnow"}

def island_mats():
    mm = {k: mat("isl-" + k, c, r, me) for k, (c, r, me) in PAL.items()}
    for k, (c, e) in EMIT.items(): mm[k] = mat("isl-" + k, c, 0.3, 0.0, e); mm[k].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 3.5
    return mm

def hgrid(S, keys, prof, R=34, SEG=112, wob=0.1, seed=1, split=None):
    """A hill as a height field over a wobbly disc of radius 1: prof(r) = height at radius r; faces go to a material by
    their height (split(h, noise) -> key). Faces are wound to look up, so no normal recalc is needed (the patches are open)."""
    rnd = random.Random(seed); ph = [rnd.uniform(0, 6.28) for _ in range(8)]
    wf_ = lambda a: 1 + wob * (math.sin(2 * a + ph[0]) + 0.6 * math.sin(3 * a + ph[1]) + 0.35 * math.sin(5 * a + ph[2]))
    nz = lambda a, r: 0.5 + 0.5 * math.sin(4 * a + ph[3] + 5 * r) * math.cos(7 * r + ph[4] + 2 * a) + 0.25 * math.sin(11 * a + ph[5] + 9 * r)
    P = {}
    def pt(i, j):
        r = i / R; a = j * 2 * math.pi / SEG; h = prof(r) * (1 + 0.22 * (nz(a, r) - 0.5) * (1 - r) * 2) if i < R else 0.0
        return (r * wf_(a) * math.cos(a), r * wf_(a) * math.sin(a), max(0.0, h))
    for i in range(R):
        for j in range(SEG):
            q = [pt(i, j), pt(i + 1, j), pt(i + 1, j + 1), pt(i, j + 1)]; hm = sum(p[2] for p in q) / 4; a = (j + 0.5) * 2 * math.pi / SEG
            k = split(hm, nz(a, (i + 0.5) / R)) if split else keys[0]
            if i == 0: madd(S[k], [q[0], q[1], q[2]], [(0, 1, 2)])
            else: madd(S[k], q, [(0, 1, 2, 3)])
    # a skirt under the rim, so the hill meets the ground with no gap
    for j in range(SEG):
        a, b = pt(R, j), pt(R, j + 1); madd(S[keys[0]], [a, (a[0], a[1], -0.2), (b[0], b[1], -0.2), b], [(0, 3, 2, 1)])

def p_hill(S):
    hgrid(S, ["tgrass", "tgrass2"], lambda r: (0.5 + 0.5 * math.cos(math.pi * min(1, r))) ** 1.3, seed=3, split=lambda h, n: "tgrass2" if n > 0.72 else "tgrass")
    for (x, y, s) in ((0.25, 0.1, 0.07), (-0.3, 0.32, 0.05), (0.05, -0.42, 0.06)):   # a few rocks that break the green
        z = 0.5 * (0.5 + 0.5 * math.cos(math.pi * math.hypot(x, y))) ** 1.3
        with xf(S, T3(x, y, z)): orb(S["trock"], 0, 0, 0, s, 0.7, 10); orb(S["trock2"], s * 0.9, s * 0.4, -s * 0.2, s * 0.6, 0.7, 8)
def p_mount(S):
    prof = lambda r: (1 - min(1, r)) ** 1.25 * (0.86 + 0.14 * math.cos(9 * r))
    hgrid(S, ["tgrass", "trock"], prof, R=44, SEG=144, wob=0.14, seed=9, split=lambda h, n: "tsnow" if h > 0.6 + 0.1 * n else ("trock2" if n > 0.6 else "trock") if h > 0.24 + 0.12 * n else ("tgrass2" if n > 0.7 else "tgrass"))
def p_lake(S):
    rnd = random.Random(4); ph = [rnd.uniform(0, 6.28) for _ in range(4)]; N = 72
    rr = lambda a, k=1.0: k * (1 + 0.16 * math.sin(2 * a + ph[0]) + 0.09 * math.sin(3 * a + ph[1]) + 0.05 * math.sin(5 * a + ph[2]))
    ring = lambda k, z: [(rr(i * 2 * math.pi / N, k) * math.cos(i * 2 * math.pi / N), rr(i * 2 * math.pi / N, k) * math.sin(i * 2 * math.pi / N), z) for i in range(N)]
    def disc(m, k, z0, z1):
        a, b = ring(k, z1), ring(k, z0); n0 = len(m.bm.verts); vs = [m.bm.verts.new(P(v)) for v in a + b]
        m.bm.faces.new(vs[:N]); m.bm.faces.new(list(reversed(vs[N:])))
        for i in range(N): m.bm.faces.new([vs[i], vs[N + i], vs[N + (i + 1) % N], vs[(i + 1) % N]])
    disc(S["bank"], 1.0, -0.05, 0.012); disc(S["water"], 0.9, -0.04, 0.022)
    for i in range(26):                                             # reeds in clumps on the bank
        a = rnd.uniform(0, 6.28); r = rr(a, rnd.uniform(0.9, 0.98)); h = rnd.uniform(0.05, 0.09)
        cz(S["reed"], r * math.cos(a), r * math.sin(a), 0.01, h, 0.006, 0.002, 5); orb(S["wood2"], r * math.cos(a), r * math.sin(a), h, 0.008, 1.8, 6)
    for i in range(7):
        a = rnd.uniform(0, 6.28); r = rr(a, rnd.uniform(0.2, 0.7)); cz(S["lily"], r * math.cos(a), r * math.sin(a), 0.022, 0.027, 0.035, 0.035, 12)
        if i % 2 == 0: orb(S["pink"], r * math.cos(a), r * math.sin(a), 0.032, 0.012, 0.8, 8)
    orb(S["trock"], 0.3, -0.2, 0.01, 0.07, 0.6, 10); orb(S["trock2"], 0.36, -0.16, 0.0, 0.045, 0.7, 8)
    with xf(S, T3(-0.25, 0.3, 0.022) @ RZd(35)): rowboat(S, 0.16)
def rowboat(S, L):
    hloft(S["wood"], [(x * L, [(-w * L, 0.0), (w * L, 0.0), (w * L * 1.25, 0.22 * L), (-w * L * 1.25, 0.22 * L)]) for (x, w) in ((-0.5, 0.05), (-0.3, 0.16), (0.1, 0.19), (0.4, 0.12), (0.5, 0.02))])
    for x in (-0.15, 0.15): bx(S["wood2"], x * L - 0.03 * L, x * L + 0.03 * L, -0.2 * L, 0.2 * L, 0.2 * L, 0.24 * L)
def p_field(key, key2):
    def f(S):
        bx(S["soil"], -0.5, 0.5, -0.5, 0.5, -0.05, 0.012); n = 18
        for i in range(n):                                          # furrows: a rounded ridge per row, every other one a shade darker
            y = -0.47 + (i + 0.5) * 0.94 / n; k = key if i % 2 == 0 else key2
            hloft(S[k], [(x, [(y - 0.021, 0.012), (y + 0.021, 0.012), (y + 0.012, 0.05), (y - 0.012, 0.05)]) for x in (-0.47, 0.47)])
        for (x0, x1, y0, y1) in ((-0.5, 0.5, -0.5, -0.485), (-0.5, 0.5, 0.485, 0.5), (-0.5, -0.49, -0.5, 0.5), (0.49, 0.5, -0.5, 0.5)): bx(S["hedge"], x0, x1, y0, y1, 0.0, 0.16)
        for (x, y) in ((-0.495, -0.49), (0.495, -0.49), (-0.495, 0.49), (0.495, 0.49)): cz(S["wood2"], x, y, 0, 0.24, 0.012, 0.012, 6)
    return f
def p_bale(S):
    cy(S["wheat"], 0, -0.16, 0.16, 0.17, 0.17, 0.17, 20); cy(S["wheat2"], 0, -0.165, -0.16, 0.17, 0.1, 0.1, 16); cy(S["wheat2"], 0, 0.16, 0.165, 0.17, 0.1, 0.1, 16)
    for y in (-0.08, 0.08): cy(S["wood2"], 0, y - 0.008, y + 0.008, 0.17, 0.174, 0.174, 20)
def p_windmill(S):
    cz(S["stone_s"], 0, 0, 0, 0.5, 0.62, 0.56, 24); cz(S["white_s"], 0, 0, 0.5, 2.3, 0.54, 0.36, 24); cz(S["wood2"], 0, 0, 1.05, 1.12, 0.66, 0.66, 24)
    for q in range(12):
        with xf(S, RZd(q * 30)): bx(S["wood"], 0.6, 0.66, -0.02, 0.02, 1.12, 1.3); bx(S["wood2"], 0.5, 0.62, -0.025, 0.025, 0.86, 1.05)
    cz(S["wood"], 0, 0, 1.3, 1.33, 0.67, 0.67, 24)
    cz(S["roof_s"], 0, 0, 2.3, 2.42, 0.42, 0.4, 24); cz(S["roof_s"], 0, 0, 2.42, 2.95, 0.4, 0.04, 24); orb(S["gold_s"], 0, 0, 2.96, 0.05, 1.0, 10)
    bx(S["wood2"], -0.16, 0.16, -0.58, -0.5, 0.0, 0.62); bx(S["dark"], -0.11, 0.11, -0.6, -0.57, 0.0, 0.52)
    for (z, a) in ((0.95, 40), (1.55, 150), (1.6, 265), (2.0, 0)):
        with xf(S, RZd(a)): bx(S["win"], -0.06, 0.06, -0.56 + 0.1 * (z - 0.5), -0.5 + 0.1 * (z - 0.5), z, z + 0.2); bx(S["wood2"], -0.08, 0.08, -0.57 + 0.1 * (z - 0.5), -0.5 + 0.1 * (z - 0.5), z - 0.03, z)
    cy(S["wood2"], 0, -0.62, -0.3, 2.42, 0.07, 0.07, 12)                # the windshaft: the sails turn on it (hub at y = -0.62, z = 2.42)
def p_sails(S):
    orb(S["wood2"], 0, 0, 0, 0.1, 1.0, 12)
    for q in range(4):
        with xf(S, Matrix.Rotation(q * math.pi / 2, 4, "Y")):
            bx(S["wood"], -0.03, 0.03, -0.03, 0.03, 0.0, 1.7); bx(S["wood2"], 0.03, 0.4, -0.012, 0.012, 0.32, 0.36); bx(S["wood2"], 0.03, 0.4, -0.012, 0.012, 1.62, 1.66)
            for i in range(7): bx(S["wood"], 0.03, 0.4, -0.01, 0.01, 0.36 + i * 0.18, 0.39 + i * 0.18)
            for i in range(3): bx(S["wood"], 0.12 + i * 0.13, 0.14 + i * 0.13, -0.01, 0.01, 0.32, 1.66)
            bx(S["white"], 0.04, 0.39, 0.0, 0.006, 0.36, 1.62)
def p_turbine(S):
    cz(S["stone_s"], 0, 0, 0, 0.12, 0.34, 0.3, 20); cz(S["white_s"], 0, 0, 0.12, 4.4, 0.16, 0.085, 20); cz(S["iron_s"], 0, 0, 1.2, 1.24, 0.15, 0.15, 20)
    bx(S["dark"], -0.05, 0.05, -0.165, -0.14, 0.14, 0.42)
    with xf(S, RZd(90)): hloft(S["white"], [(x, [(-w, 4.42 - 0.9 * w), (w, 4.42 - 0.9 * w), (w, 4.42 + w), (-w, 4.42 + w)]) for (x, w) in ((-0.5, 0.06), (-0.3, 0.14), (0.1, 0.15), (0.36, 0.1))])
    orb(S["red_s"], 0, 0.3, 4.6, 0.03, 1.0, 8)                           # hub at y = -0.42, z = 4.42
def p_rotor(S):
    with xf(S, Matrix.Rotation(math.pi / 2, 4, "X")): cz(S["white_s"], 0, 0, -0.05, 0.22, 0.13, 0.02, 16)
    for q in range(3):
        with xf(S, Matrix.Rotation(q * 2 * math.pi / 3, 4, "Y")):
            secs = [(z, c, t) for (z, c, t) in ((0.1, 0.07, 0.05), (0.4, 0.17, 0.035), (1.1, 0.11, 0.02), (1.8, 0.03, 0.008))]
            vs = []; fs = []
            for (z, c, t) in secs: vs += [(-0.3 * c, -t, z), (0.7 * c, -t * 0.4, z), (0.7 * c, t * 0.4, z), (-0.3 * c, t, z)]
            for i in range(len(secs) - 1):
                for j in range(4): fs.append((i * 4 + j, i * 4 + (j + 1) % 4, (i + 1) * 4 + (j + 1) % 4, (i + 1) * 4 + j))
            fs += [(3, 2, 1, 0), tuple(range((len(secs) - 1) * 4, len(secs) * 4))]; madd(S["white"], vs, fs)
            bx(S["red"], -0.012, 0.022, -0.009, 0.009, 1.62, 1.8)
def p_mast(S):
    """The mooring spire of the mothership: a gothic pylon on a stepped base, a lit shaft, a ring gallery, a beacon."""
    for i, (r, z0, z1) in enumerate(((2.0, 0, 0.3), (1.6, 0.3, 0.6), (1.25, 0.6, 1.0))): cz(S["stone_s"], 0, 0, z0, z1, r, r - 0.08, 8); cz(S["gold_s"], 0, 0, z1 - 0.03, z1, r - 0.04, r - 0.04, 8)
    for q in range(8):
        with xf(S, RZd(q * 45 + 22.5)): hloft(S["stone"], [(x, [(-0.09, 0.3), (0.09, 0.3), (0.06, zt), (-0.06, zt)]) for (x, zt) in ((2.3, 0.5), (1.5, 2.2), (0.75, 4.6))]); cz(S["gold_s"], 2.25, 0, 0.5, 1.1, 0.07, 0.0, 6)
    spire2(S, 0, 0, 1.0, 0.62, 4.6, 2.6, wall="stone_s", roof="roof_s")
    cz(S["stone_s"], 0, 0, 5.2, 5.36, 1.15, 1.15, 8); cz(S["gold_s"], 0, 0, 5.36, 5.42, 1.2, 1.2, 8)
    for q in range(8):
        with xf(S, RZd(q * 45)): cz(S["gold_s"], 1.08, 0, 5.42, 5.75, 0.03, 0.03, 6); bx(S["gold_s"], 1.06, 1.1, -0.45, 0.45, 5.72, 5.76)
    orb(S["glow_s"], 0, 0, 9.3, 0.22, 1.0, 16); cz(S["gold_s"], 0, 0, 9.1, 9.14, 0.34, 0.34, 16)
    for q in range(4):
        with xf(S, RZd(q * 90)): bx(S["red"], 0.69, 0.71, -0.22, 0.22, 2.6, 4.3); bx(S["gold_s"], 0.69, 0.72, -0.25, 0.25, 4.27, 4.33)
def p_stones(S):
    rnd = random.Random(7); cz(S["tgrass2"], 0, 0, 0, 0.05, 2.4, 2.3, 40)
    for i in range(12):
        a = i * math.pi / 6; h = rnd.uniform(0.9, 1.2)
        with xf(S, T3(1.9 * math.cos(a), 1.9 * math.sin(a), 0) @ RZd(math.degrees(a) + rnd.uniform(-8, 8))):
            madd(S["trock" if i % 3 else "trock2"],
                [(-0.13, -0.22, 0), (0.13, -0.22, 0), (0.13, 0.22, 0), (-0.13, 0.22, 0), (-0.1, -0.17, h), (0.1, -0.19, h * 0.96), (0.1, 0.18, h), (-0.1, 0.16, h * 0.93)], [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
            if i % 2 == 0: bx(S["trock2"], -0.14, 0.14, -0.2, 0.75, h - 0.02, h + 0.14)
    bx(S["trock"], -0.45, 0.45, -0.25, 0.25, 0.05, 0.34); bx(S["trock2"], -0.5, 0.5, -0.3, 0.3, 0.34, 0.42); orb(S["fire_s"], 0, 0, 0.5, 0.08, 1.3, 10)
def p_rock(S):
    rnd = random.Random(12)
    for (x, y, r, h) in ((0, 0, 0.55, 1.0), (0.5, 0.2, 0.36, 0.6), (-0.42, 0.3, 0.3, 0.45), (0.1, -0.5, 0.26, 0.36), (-0.55, -0.25, 0.2, 0.22)):
        n = 9; vs = [(x + r * (1 + rnd.uniform(-0.2, 0.2)) * math.cos(i * 2 * math.pi / n), y + r * (1 + rnd.uniform(-0.2, 0.2)) * math.sin(i * 2 * math.pi / n), -0.4) for i in range(n)]
        vs += [(x + 0.55 * r * math.cos(i * 2 * math.pi / n + 0.3) + rnd.uniform(-0.04, 0.04), y + 0.55 * r * math.sin(i * 2 * math.pi / n + 0.3), h * rnd.uniform(0.55, 0.75)) for i in range(n)]; vs.append((x + 0.1 * r, y, h))
        fs = [tuple(reversed(range(n)))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [(n + i, n + (i + 1) % n, 2 * n) for i in range(n)]
        madd(S["trock" if r > 0.3 else "trock2"], vs, fs)
    orb(S["tgrass2"], 0.02, 0.0, 0.86, 0.2, 0.35, 10)
def p_boat(S):
    hloft(S["white"], [(x, [(0.0, zk), (w * 0.7, zk + 0.06), (w, 0.3), (-w, 0.3), (-w * 0.7, zk + 0.06)]) for (x, w, zk) in ((-1.0, 0.22, 0.05), (-0.6, 0.36, -0.1), (0.2, 0.4, -0.14), (0.8, 0.24, -0.06), (1.15, 0.02, 0.12))])
    hloft(S["blue"], [(x, [(-w - 0.01, 0.24), (w + 0.01, 0.24), (w + 0.01, 0.31), (-w - 0.01, 0.31)]) for (x, w) in ((-1.0, 0.22), (-0.6, 0.36), (0.2, 0.4), (0.8, 0.24), (1.15, 0.02))])
    bx(S["wood"], -0.75, 0.6, -0.26, 0.26, 0.3, 0.33); bx(S["white"], -0.4, 0.1, -0.17, 0.17, 0.33, 0.52); bx(S["blue"], -0.42, 0.12, -0.19, 0.19, 0.52, 0.55)
    for x in (-0.3, -0.1):
        for s in (-1, 1): bx(S["dark"], x, x + 0.1, s * 0.17, s * 0.175, 0.39, 0.47)
    cz(S["wood2"], 0.2, 0, 0.3, 2.5, 0.03, 0.02, 8); cx(S["wood2"], -0.75, 0.2, 0, 0.62, 0.02, 0.02, 8)
    madd(S["white"], [(0.17, 0.012, 0.7), (-0.72, 0.012, 0.66), (0.17, 0.012, 2.4), (0.17, -0.012, 0.7), (-0.72, -0.012, 0.66), (0.17, -0.012, 2.4)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
    madd(S["red"], [(0.24, 0.012, 0.55), (1.1, 0.012, 0.36), (0.24, 0.012, 2.2), (0.24, -0.012, 0.55), (1.1, -0.012, 0.36), (0.24, -0.012, 2.2)], [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)])
    madd(S["red"], [(0.2, 0, 2.5), (0.2, 0, 2.38), (-0.05, 0, 2.44), (0.2, 0.01, 2.5), (0.2, 0.01, 2.38), (-0.05, 0.01, 2.44)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
def p_balloon(S, a="red", b="yellow"):
    prof = [(0.0, 3.0), (0.45, 2.94), (0.85, 2.7), (1.05, 2.3), (1.1, 1.95), (0.98, 1.5), (0.7, 1.05), (0.42, 0.78), (0.3, 0.66)]; N = 16
    for j in range(N):                                               # sixteen gores, two colours turn about
        a0, a1 = j * 2 * math.pi / N, (j + 1) * 2 * math.pi / N; k = a if j % 2 == 0 else b; vs = []; fs = []
        for (r, z) in prof:
            for sub in range(3): aa = a0 + (a1 - a0) * sub / 2; vs.append((r * math.cos(aa), r * math.sin(aa), z))
        for i in range(len(prof) - 1):
            for sub in range(2): fs.append((i * 3 + sub, (i + 1) * 3 + sub, (i + 1) * 3 + sub + 1, i * 3 + sub + 1))
        madd(S[k + "_s"], vs, fs)
    cz(S["wood2"], 0, 0, 0.62, 0.68, 0.31, 0.31, 16); cz(S["fire_s"], 0, 0, 0.36, 0.56, 0.05, 0.09, 10)
    for q in range(4):
        with xf(S, RZd(q * 90 + 45)): madd(S["wood2"], [(0.17, -0.008, 0.26), (0.17, 0.008, 0.26), (0.3, 0.008, 0.66), (0.3, -0.008, 0.66), (0.186, -0.008, 0.26), (0.186, 0.008, 0.26), (0.316, 0.008, 0.66), (0.316, -0.008, 0.66)], [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
    bx(S["wood"], -0.17, 0.17, -0.17, 0.17, 0.0, 0.26); bx(S["wood2"], -0.19, 0.19, -0.19, 0.19, 0.24, 0.28); bx(S["wood2"], -0.19, 0.19, -0.19, 0.19, 0.0, 0.03)
def p_sheep(S):
    orb(S["wool_s"], 0, 0, 0.17, 0.12, 0.8, 12); orb(S["wool_s"], 0.07, 0, 0.19, 0.09, 0.9, 10); orb(S["wool_s"], -0.08, 0, 0.18, 0.09, 0.9, 10); orb(S["face_s"], 0.17, 0, 0.21, 0.045, 1.1, 10)
    for (x, y) in ((0.08, 0.05), (0.08, -0.05), (-0.08, 0.05), (-0.08, -0.05)): cz(S["face_s"], x, y, 0, 0.11, 0.014, 0.014, 6)
def p_umbrella(S):
    cz(S["white"], 0, 0, 0, 0.42, 0.012, 0.012, 6)
    for j in range(8):
        a0, a1 = j * math.pi / 4, (j + 1) * math.pi / 4; madd(S["red" if j % 2 == 0 else "white"], [(0, 0, 0.5), (0.36 * math.cos(a0), 0.36 * math.sin(a0), 0.4), (0.36 * math.cos(a1), 0.36 * math.sin(a1), 0.4), (0, 0, 0.47)], [(0, 1, 2), (3, 2, 1)])
    bx(S["blue"], 0.1, 0.52, -0.1, 0.1, 0.0, 0.012); bx(S["yellow"], -0.5, -0.1, 0.12, 0.3, 0.0, 0.012)
def p_pier(S):
    bx(S["wood"], 0, 6.0, -0.35, 0.35, 0.2, 0.26)
    for i in range(20): bx(S["wood2"], i * 0.3 + 0.01, i * 0.3 + 0.03, -0.35, 0.35, 0.26, 0.265)
    for i in range(7):
        for s in (-1, 1): cz(S["wood2"], i * 0.98 + 0.06, s * 0.33, -0.7, 0.46 if i % 2 == 0 else 0.26, 0.04, 0.04, 8)
    for s in (-1, 1): bx(S["wood2"], 0.06, 5.94, s * 0.33 - 0.012, s * 0.33 + 0.012, 0.4, 0.43)
    with xf(S, T3(6.3, 0, 0.0)): orb(S["red_s"], 0, 0, 0.05, 0.12, 1.0, 10); cz(S["white_s"], 0, 0, 0.12, 0.3, 0.02, 0.02, 6)

PROPS = [("hill", p_hill, None), ("mount", p_mount, None), ("lake", p_lake, None), ("field:wheat", p_field("wheat", "wheat2"), None), ("field:crop", p_field("crop", "crop2"), None), ("field:lav", p_field("lav", "lav2"), None),
         ("bale", p_bale, None), ("windmill", p_windmill, None), ("windmill:sails", p_sails, None), ("turbine", p_turbine, None), ("turbine:rotor", p_rotor, None), ("mast", p_mast, None), ("stones", p_stones, None),
         ("rock", p_rock, None), ("boat", p_boat, None), ("balloon:0", lambda S: p_balloon(S, "red", "yellow"), None), ("balloon:1", lambda S: p_balloon(S, "blue", "white"), None), ("sheep", p_sheep, None), ("umbrella", p_umbrella, None), ("pier", p_pier, None)]
