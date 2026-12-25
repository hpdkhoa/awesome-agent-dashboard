# UI/UX Hall preview kit: the watchtower (the owner, 2026-12-24: "same idea with the report, I want another "UI/UX Hall"
# goes default with the dashboard", picked "B. Watchtower with a scanning beam", then "I accepted, give me preview").
# Three designs of our own on one rock islet in the town's river; the lamp head of each is its own mesh so the engine
# turns it to the house the beam is on. Preview only. Exec'd after ship_kit.py and ship_kit2.py (uses cz, bx, madd, xf,
# revolve, orb, htorus, T3, RZd, statue, lantern, pennon, Mesh, mat). Tower space: origin = islet middle, z = 0 the
# river bed line (water top 0.03), +x = the town side (the footbridge to the bank).
import math, bmesh
from mathutils import Matrix, Vector

def tube(m, a, b, r, seg=10, r1=None):
    """A round bar from point a to point b."""
    a, b = Vector(a), Vector(b); d = b - a; L = d.length
    if L < 1e-6: return
    q = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
    bmesh.ops.create_cone(m.bm, cap_ends=True, segments=seg, radius1=r, radius2=r if r1 is None else r1, depth=L, matrix=CUR[-1] @ Matrix.Translation((a + b) / 2) @ q)
def plate(m, xz, t=0.005):
    """A thin flat plate in the xz plane (a vane, a flag), both sides closed."""
    n = len(xz); madd(m, [(x, -t, z) for x, z in xz] + [(x, t, z) for x, z in xz], [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(k, k + n, (k + 1) % n + n, (k + 1) % n) for k in range(n)])
def ring8(m, z0, z1, r0, r1=None, seg=8): cz(m, 0, 0, z0, z1, r0, r0 if r1 is None else r1, seg)
def around(n, deg0=0.0):
    """Frames turned round z, n of them."""
    for k in range(n): yield k, T3(0, 0, 0) @ RZd(deg0 + k * 360.0 / n)
def lancet(S, r, z0, z1, hw, key="win", hood="gold"):
    """A pointed lit window on the face at +x = r of the current frame, with a hood and a sill."""
    bx(S[key], r - 0.01, r + 0.012, -hw, hw, z0, z1)
    madd(S[key], [(r + 0.012, -hw, z1), (r + 0.012, hw, z1), (r + 0.012, 0, z1 + 1.6 * hw), (r - 0.01, -hw, z1), (r - 0.01, hw, z1), (r - 0.01, 0, z1 + 1.6 * hw)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
    for q in (-1, 1): tube(S[hood], (r + 0.02, q * (hw + 0.02), z1), (r + 0.02, 0, z1 + 1.6 * hw + 0.04), 0.012, 6)
    bx(S["trim"], r, r + 0.035, -hw - 0.03, hw + 0.03, z0 - 0.03, z0); bx(S["trim"], r, r + 0.02, -0.008, 0.008, z0, z1 + 1.4 * hw)
def rail(S, r, z, h, n, post="brass", top="brass_s", bar=0.012):
    """A round railing: n balusters, a top rail and a mid rail."""
    for k, M in around(n):
        with xf(None, M): cz(S[post], r, 0, z, z + h, bar, bar, 6)
    with xf(None, T3(0, 0, z + h)): htorus(S[top], r, bar * 1.5, 64, 8)
    with xf(None, T3(0, 0, z + h * 0.5)): htorus(S[top], r, bar * 0.9, 64, 6)

def islet(S, bank=1.75):
    """The rock the tower stands on, a grass cap, loose boulders, a footbridge to the bank with posts and rails, a small
    landing with mooring posts and a rowing boat."""
    seg = 56; wob = lambda a: 1 + 0.07 * math.sin(3 * a + 1.0) + 0.05 * math.sin(5 * a + 2.2) + 0.025 * math.sin(9 * a + 0.6)
    prof = [(1.5, -0.12), (1.46, 0.06), (1.38, 0.24), (1.26, 0.42), (1.14, 0.52), (1.04, 0.56)]
    rings = [[S["rock_s"].bm.verts.new(P((r * wob(2 * math.pi * k / seg + 0.15 * i) * math.cos(2 * math.pi * k / seg), r * wob(2 * math.pi * k / seg + 0.15 * i) * math.sin(2 * math.pi * k / seg), z))) for k in range(seg)] for i, (r, z) in enumerate(prof)]
    for a, b in zip(rings, rings[1:]):
        for k in range(seg): S["rock_s"].bm.faces.new([a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]])
    revolve(S["grass_s"], [(0, 0.60), (0.6, 0.595), (0.98, 0.57), (1.05, 0.54), (0, 0.5)], 56)
    for k, (a, r, s) in enumerate([(0.5, 1.5, 0.2), (1.4, 1.46, 0.14), (2.3, 1.55, 0.24), (3.3, 1.48, 0.16), (4.1, 1.56, 0.21), (5.2, 1.47, 0.18), (5.9, 1.6, 0.12), (2.9, 1.7, 0.1)]):
        orb(S["rock_s"], r * math.cos(a), r * math.sin(a), 0.04, s, 0.75, 14)
    # the footbridge: a plank deck on trestles from the rock to the bank, posts and two rails a side
    x0, x1, zd = 0.95, bank + 0.55, 0.5
    bx(S["wood"], x0, x1, -0.17, 0.17, zd, zd + 0.035)
    n = 12
    for k in range(n): bx(S["wood2"], x0 + (k + 0.08) * (x1 - x0) / n, x0 + (k + 0.92) * (x1 - x0) / n, -0.165, 0.165, zd + 0.035, zd + 0.048)
    for xx in (1.25, 1.65, 2.05):
        for q in (-1, 1): cz(S["wood"], xx, q * 0.15, -0.1, zd, 0.028, 0.028, 8)
        tube(S["wood"], (xx, -0.15, 0.12), (xx, 0.15, zd - 0.06), 0.014, 6)
    for q in (-1, 1):
        for k in range(5): cz(S["wood"], x0 + 0.06 + k * (x1 - x0 - 0.12) / 4, q * 0.16, zd, zd + 0.2, 0.016, 0.016, 6)
        tube(S["wood"], (x0, q * 0.16, zd + 0.2), (x1, q * 0.16, zd + 0.2), 0.013, 6); tube(S["wood"], (x0, q * 0.16, zd + 0.11), (x1, q * 0.16, zd + 0.11), 0.009, 6)
    # a landing on the river side with two mooring posts and a rowing boat
    with xf(None, RZd(258)):
        bx(S["wood"], 1.2, 1.75, -0.22, 0.22, 0.13, 0.165)
        for (px, py) in ((1.25, -0.2), (1.25, 0.2), (1.7, -0.2), (1.7, 0.2)): cz(S["wood"], px, py, -0.1, 0.24, 0.026, 0.026, 8)
        with xf(None, T3(2.0, 0.0, 0.03) @ RZd(80)):
            hloft(S["boat_s"], [(-0.3, [(0.0, 0.02), (0.01, 0.1), (-0.01, 0.1)]), (-0.15, [(0.0, 0.0), (0.1, 0.03), (0.12, 0.11), (-0.12, 0.11), (-0.1, 0.03)]), (0.1, [(0.0, 0.0), (0.11, 0.03), (0.13, 0.11), (-0.13, 0.11), (-0.11, 0.03)]), (0.3, [(0.0, 0.02), (0.07, 0.04), (0.08, 0.1), (-0.08, 0.1), (-0.07, 0.04)])][1:])
            bx(S["wood2"], -0.08, -0.03, -0.115, 0.115, 0.075, 0.09); bx(S["wood2"], 0.1, 0.15, -0.115, 0.115, 0.075, 0.09)
            tube(S["wood"], (0.0, 0.12, 0.11), (0.08, 0.42, 0.04), 0.008, 5); tube(S["wood"], (0.0, -0.12, 0.11), (0.08, -0.42, 0.04), 0.008, 5)
    return 0.6

# ---------------- A: the gothic beacon (the Report ship's family: stone, gold, lit lancets, buttresses) ----------------
def tower_A(S, H):
    z0 = islet(S)
    ring8(S["stone"], z0 - 0.06, z0 + 0.22, 1.02, 0.98); ring8(S["trim"], z0 + 0.22, z0 + 0.3, 1.04); ring8(S["gold"], z0 + 0.3, z0 + 0.33, 1.0)
    for k, M in around(4, 45):   # steps to the door side and the four statues on the plinth corners
        with xf(None, M): statue(S, 0.86, 0, z0 + 0.33, 0.62, 0)
    stages = [(z0 + 0.33, 3.5, 0.74, 0.66), (3.5, 5.7, 0.62, 0.55), (5.7, 6.95, 0.51, 0.47)]
    for i, (a, b, r0, r1) in enumerate(stages):
        ring8(S["stone"], a, b, r0, r1); ring8(S["trim"], b - 0.09, b, r1 + 0.07); ring8(S["gold"], b, b + 0.035, r1 + 0.1); ring8(S["trim"], a, a + 0.12, r0 + 0.05)
        rows = 3 if i == 0 else 2
        for k, M in around(8, 22.5):
            with xf(None, M):
                for q in range(rows):
                    za = a + (b - a) * (0.14 + q * 0.8 / rows); zb = za + (b - a) * 0.42 / rows
                    rr = (r0 + (r1 - r0) * ((za + zb) / 2 - a) / (b - a)) * math.cos(math.radians(22.5))
                    lancet(S, rr, za, zb, 0.07 - 0.012 * i)
        for k, M in around(8, 0):   # corner shafts with a gold cap
            with xf(None, M):
                tube(S["trim"], (r0 + 0.012, 0, a), (r1 + 0.012, 0, b), 0.035, 8); cz(S["gold_s"], r1 + 0.03, 0, b + 0.035, b + 0.2 - 0.03 * i, 0.04, 0.0, 6)
    # eight flying buttresses with pinnacles
    for k, M in around(8, 0):
        with xf(None, M):
            madd(S["stone"], [(0.7, -0.05, z0 + 0.3), (1.34, -0.05, z0 + 0.3), (0.7, -0.05, 2.55), (0.7, 0.05, z0 + 0.3), (1.34, 0.05, z0 + 0.3), (0.7, 0.05, 2.55)], [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)])
            bx(S["stone"], 1.22, 1.4, -0.07, 0.07, z0 - 0.05, z0 + 1.0); bx(S["trim"], 1.2, 1.42, -0.085, 0.085, z0 + 1.0, z0 + 1.06)
            cz(S["gold_s"], 1.31, 0, z0 + 1.06, z0 + 1.5, 0.075, 0.0, 6); orb(S["gold_s"], 1.31, 0, z0 + 1.5, 0.025, 1, 8)
            tube(S["gold"], (1.24, 0, z0 + 0.95), (0.72, 0, 2.5), 0.014, 6)
            bx(S["win"], 0.9, 1.1, -0.052, 0.052, z0 + 0.5, z0 + 0.85)
    # the door on the footbridge side: a pointed arch in a gold frame, two steps
    with xf(None, RZd(0)):
        r = 0.74 * math.cos(math.radians(22.5))
        bx(S["dark"], r - 0.01, r + 0.03, -0.13, 0.13, z0 + 0.33, z0 + 0.82); madd(S["dark"], [(r + 0.03, -0.13, z0 + 0.82), (r + 0.03, 0.13, z0 + 0.82), (r + 0.03, 0, z0 + 1.05), (r - 0.01, -0.13, z0 + 0.82), (r - 0.01, 0.13, z0 + 0.82), (r - 0.01, 0, z0 + 1.05)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
        for q in (-1, 1): tube(S["gold"], (r + 0.04, q * 0.15, z0 + 0.33), (r + 0.04, q * 0.15, z0 + 0.82), 0.018, 6); tube(S["gold"], (r + 0.04, q * 0.15, z0 + 0.82), (r + 0.04, 0, z0 + 1.09), 0.018, 6)
        bx(S["trim"], r, 1.0, -0.22, 0.22, z0 - 0.02, z0 + 0.12); bx(S["trim"], r, 0.9, -0.2, 0.2, z0 + 0.12, z0 + 0.22)
    # the gallery: corbels, a deck, a pierced balustrade with posts, hung lanterns and two banners
    zg = 6.95
    for k, M in around(16, 0):
        with xf(None, M): madd(S["trim"], [(0.47, -0.03, zg - 0.28), (0.82, -0.03, zg), (0.47, -0.03, zg), (0.47, 0.03, zg - 0.28), (0.82, 0.03, zg), (0.47, 0.03, zg)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
    ring8(S["stone"], zg, zg + 0.06, 0.86, 0.86, 16); ring8(S["gold"], zg + 0.06, zg + 0.08, 0.88, 0.88, 16)
    for k, M in around(16, 11.25):
        with xf(None, M):
            bx(S["stone"], 0.79, 0.84, -0.03, 0.03, zg + 0.08, zg + 0.3); cz(S["gold_s"], 0.815, 0, zg + 0.3, zg + 0.4, 0.03, 0.0, 6)
            bx(S["trim"], 0.8, 0.83, -0.16, 0.16, zg + 0.22, zg + 0.25); bx(S["trim"], 0.8, 0.83, -0.16, 0.16, zg + 0.1, zg + 0.12)
            for q in (-0.09, 0.0, 0.09): bx(S["trim"], 0.805, 0.825, q - 0.012, q + 0.012, zg + 0.12, zg + 0.22)
    for k, M in around(8, 22.5):
        with xf(None, M): lantern(S, 0.7, 0, zg - 0.02, 0.045, 0.16)
    for k, M in around(2, 90):
        with xf(None, M @ T3(0.86, 0, 0) @ RZd(90)): pennon(S, 0, 0, zg - 0.02, 0.36, 1.05)
    # the lantern: eight columns with pointed arches, open to every side
    zl = zg + 0.08; zt = zl + 1.05
    ring8(S["trim"], zl, zl + 0.1, 0.5, 0.5, 16)
    for k, M in around(8, 0):
        with xf(None, M):
            cz(S["stone_s"], 0.44, 0, zl + 0.1, zt - 0.2, 0.04, 0.034, 10); cz(S["gold_s"], 0.44, 0, zt - 0.24, zt - 0.18, 0.05, 0.06, 10); cz(S["gold_s"], 0.44, 0, zl + 0.1, zl + 0.15, 0.055, 0.045, 10)
            a = math.radians(45); x2, y2 = 0.44 * math.cos(a), 0.44 * math.sin(a); xm, ym = 0.44 * math.cos(a / 2) * 0.99, 0.44 * math.sin(a / 2) * 0.99
            tube(S["gold"], (0.44, 0, zt - 0.2), (xm, ym, zt - 0.02), 0.016, 6); tube(S["gold"], (x2, y2, zt - 0.2), (xm, ym, zt - 0.02), 0.016, 6)
    ring8(S["trim"], zt - 0.03, zt + 0.05, 0.56, 0.6, 16); ring8(S["gold"], zt + 0.05, zt + 0.09, 0.66, 0.66, 16)
    for k, M in around(8, 22.5):
        with xf(None, M): tube(S["trim"], (0.56, 0, zt + 0.02), (0.74, 0, zt - 0.03), 0.026, 8, 0.014); cz(S["gold_s"], 0.6, 0, zt + 0.09, zt + 0.32, 0.035, 0.0, 6)
    # the crown: a steep eight sided roof with dormers, a gold band, a ball and a spike
    zr = zt + 0.09; hs = 1.55
    ring8(S["roof_s"], zr, zr + hs, 0.6, 0.0); ring8(S["gold_s"], zr + 0.5 * hs, zr + 0.54 * hs, 0.31, 0.29)
    for k, M in around(8, 0):
        with xf(None, M): tube(S["gold"], (0.6, 0, zr), (0.0, 0, zr + hs), 0.012, 5)
    for k, M in around(4, 22.5):
        with xf(None, M): bx(S["roof"], 0.3, 0.52, -0.07, 0.07, zr + 0.1 * hs, zr + 0.28 * hs); bx(S["win"], 0.52, 0.53, -0.04, 0.04, zr + 0.13 * hs, zr + 0.25 * hs); madd(S["roof"], [(0.28, -0.09, zr + 0.28 * hs), (0.54, -0.09, zr + 0.28 * hs), (0.54, 0.09, zr + 0.28 * hs), (0.28, 0.09, zr + 0.28 * hs), (0.28, 0, zr + 0.36 * hs), (0.54, 0, zr + 0.36 * hs)], [(0, 1, 5, 4), (2, 3, 4, 5), (3, 0, 4), (1, 2, 5), (0, 3, 2, 1)])
    ztop = zr + hs; orb(S["gold_s"], 0, 0, ztop, 0.07, 1, 14); cz(S["gold_s"], 0, 0, ztop, ztop + 0.5, 0.022, 0.0, 6)
    for q in (0.2, 0.3): tube(S["gold"], (-0.09 + q * 0.2, 0, ztop + q), (0.09 - q * 0.2, 0, ztop + q), 0.008, 5)
    # the lamp head (its own mesh, turned by the engine): a brass drum on a turntable, a lit lens to +x, a hood, a counterweight
    cz(H["brass_s"], 0, 0, -0.42, -0.36, 0.2, 0.2, 20); cz(H["iron_s"], 0, 0, -0.36, -0.14, 0.05, 0.05, 10)
    cx(H["brass_s"], -0.18, 0.2, 0, 0, 0.19, 0.19, 24); cx(H["gold_s"], 0.2, 0.25, 0, 0, 0.215, 0.2, 24); cx(H["lamp_s"], 0.2, 0.27, 0, 0, 0.165, 0.11, 24)
    cx(H["iron_s"], -0.3, -0.18, 0, 0, 0.1, 0.16, 16); cx(H["gold_s"], 0.02, 0.06, 0, 0, 0.2, 0.2, 24)
    for q in (-1, 1): bx(H["iron"], -0.03, 0.03, q * 0.19, q * 0.23, -0.36, 0.04)
    return {"lamp": (0, 0, zl + 0.56), "top": ztop + 0.5, "ray": 0.2}

# ---------------- B: the observatory lighthouse (white stone, brass, glass; a dome with a telescope) ----------------
def tower_B(S, H):
    z0 = islet(S)
    prof = [(0, z0 - 0.05), (1.02, z0 - 0.05), (1.0, z0 + 0.14), (0.9, z0 + 0.3), (0.78, z0 + 0.62), (0.7, 1.9), (0.61, 3.6), (0.54, 5.2), (0.5, 6.35), (0.5, 6.6), (0, 6.6)]
    revolve(S["white_s"], prof, 64)
    rad = lambda z: next(r0 + (r1 - r0) * (z - a) / (b - a) for (r0, a), (r1, b) in zip(prof[1:-1], prof[2:-1]) if a <= z <= b)
    for (za, zb, key) in ((z0 + 0.62, z0 + 0.78, "teal_s"), (2.55, 2.95, "teal_s"), (4.55, 4.9, "teal_s"), (6.2, 6.3, "brass_s")):
        cz(S[key], 0, 0, za, zb, rad(za) + 0.008, rad(zb) + 0.008, 64)
    ring8(S["stone"], z0 - 0.06, z0 + 0.06, 1.1, 1.08, 32)
    # portholes on a spiral: a brass ring and a lit pane
    for k in range(14):
        a = k * 77.0; z = 1.25 + k * 0.36; r = rad(z)
        with xf(None, RZd(a) @ T3(r - 0.02, 0, z)):
            cx(S["brass_s"], 0, 0.045, 0, 0, 0.085, 0.085, 18); cx(S["win"], 0.03, 0.052, 0, 0, 0.062, 0.062, 18)
            bx(S["brass"], 0.045, 0.058, -0.006, 0.006, -0.062, 0.062); bx(S["brass"], 0.045, 0.058, -0.062, 0.062, -0.006, 0.006)
    # the door with a round porch roof and steps, on the footbridge side
    r = rad(z0 + 0.5)
    bx(S["door"], r - 0.06, r + 0.02, -0.12, 0.12, z0 + 0.14, z0 + 0.72); cy(S["door"], r - 0.02, -0.12, 0.12, z0 + 0.72, 0.001, 0.001, 4)
    with xf(None, T3(r - 0.02, 0, z0 + 0.72) @ Matrix.Rotation(math.radians(90), 4, "Y")): cz(S["door"], 0, 0, -0.04, 0.04, 0.12, 0.12, 20)
    bx(S["brass"], r + 0.02, r + 0.035, 0.06, 0.08, z0 + 0.4, z0 + 0.44)
    with xf(None, T3(r + 0.1, 0, z0 + 0.9)): revolve(S["teal_s"], [(0, 0.12), (0.2, 0.02), (0.22, 0.0), (0, 0.0)], 24)
    for q in (-1, 1): cz(S["brass_s"], r + 0.26, q * 0.14, z0 + 0.14, z0 + 0.9, 0.014, 0.014, 8)
    bx(S["stone"], r - 0.05, 1.08, -0.22, 0.22, z0 - 0.02, z0 + 0.14)
    # the keeper's house against the shaft: round, a cone roof, a chimney, two lit windows
    with xf(None, RZd(150) @ T3(0.98, 0, 0)):
        cz(S["white_s"], 0, 0, z0 - 0.04, z0 + 0.62, 0.4, 0.38, 32); cz(S["teal_s"], 0, 0, z0 + 0.6, z0 + 0.66, 0.44, 0.44, 32); cz(S["teal_s"], 0, 0, z0 + 0.66, z0 + 1.02, 0.43, 0.0, 32)
        cz(S["stone"], 0.2, 0.1, z0 + 0.7, z0 + 1.08, 0.045, 0.045, 8); cz(S["dark"], 0.2, 0.1, z0 + 1.08, z0 + 1.1, 0.055, 0.055, 8)
        for a in (-50, 50):
            with xf(None, RZd(a)): bx(S["win"], 0.38, 0.4, -0.06, 0.06, z0 + 0.22, z0 + 0.42); bx(S["brass"], 0.395, 0.41, -0.075, 0.075, z0 + 0.19, z0 + 0.22)
    # the main gallery: brackets, a deck with a brass rim, a railing
    zg = 6.6
    for k, M in around(20, 0):
        with xf(None, M): madd(S["white"], [(0.5, -0.02, zg - 0.3), (0.96, -0.02, zg), (0.5, -0.02, zg), (0.5, 0.02, zg - 0.3), (0.96, 0.02, zg), (0.5, 0.02, zg)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
    cz(S["white_s"], 0, 0, zg, zg + 0.05, 1.0, 1.0, 48); cz(S["brass_s"], 0, 0, zg + 0.012, zg + 0.04, 1.015, 1.015, 48)
    rail(S, 0.95, zg + 0.05, 0.26, 28)
    # the lantern room: a glass drum with brass mullions and a lattice, a base wall, a second narrow gallery
    zl = zg + 0.05
    cz(S["white_s"], 0, 0, zl, zl + 0.22, 0.6, 0.6, 32); cz(S["brass_s"], 0, 0, zl + 0.22, zl + 0.25, 0.62, 0.62, 32)
    cz(S["lampglass"], 0, 0, zl + 0.25, zl + 1.05, 0.56, 0.56, 32)
    for k, M in around(16, 0):
        with xf(None, M):
            cz(S["brass_s"], 0.565, 0, zl + 0.25, zl + 1.05, 0.014, 0.014, 6)
            a = math.radians(22.5); tube(S["brass"], (0.565, 0, zl + 0.25), (0.565 * math.cos(a), 0.565 * math.sin(a), zl + 0.65), 0.006, 4); tube(S["brass"], (0.565 * math.cos(a), 0.565 * math.sin(a), zl + 0.65), (0.565, 0, zl + 1.05), 0.006, 4)
    cz(S["brass_s"], 0, 0, zl + 1.05, zl + 1.1, 0.74, 0.74, 32); rail(S, 0.7, zl + 1.1, 0.16, 20, bar=0.008)
    # the dome: brass, ribbed, a slit with a telescope looking out, a vent ball, a weather vane, a lightning rod
    zd = zl + 1.1; R = 0.6
    revolve(S["brass_s"], [(R, zd)] and [(0, zd)] + [(R * math.cos(math.radians(a)), zd + 0.12 + R * math.sin(math.radians(a))) for a in range(0, 91, 9)], 48)
    cz(S["white_s"], 0, 0, zd, zd + 0.12, R, R, 48)
    for k, M in around(12, 0):
        with xf(None, M):
            pts = [(R * 1.012 * math.cos(math.radians(a)), 0, zd + 0.12 + R * 1.012 * math.sin(math.radians(a))) for a in range(0, 86, 12)]
            for p, q in zip(pts, pts[1:]): tube(S["gold"], p, q, 0.012, 5)
    with xf(None, RZd(-60)):
        with xf(None, T3(0, 0, zd + 0.3) @ Matrix.Rotation(math.radians(-42), 4, "Y")):
            bx(S["dark"], 0.3, 0.62, -0.1, 0.1, -0.06, 0.06); cx(S["white_s"], 0.25, 0.95, 0, 0, 0.07, 0.075, 20); cx(S["brass_s"], 0.92, 1.0, 0, 0, 0.085, 0.085, 20); cx(S["lens_s"], 0.985, 1.005, 0, 0, 0.07, 0.07, 20)
            cx(S["brass_s"], 0.4, 0.46, 0, 0, 0.085, 0.085, 20); cx(S["brass_s"], 0.5, 0.7, 0, 0.11, 0.022, 0.022, 10)
    zt = zd + 0.12 + R; orb(S["gold_s"], 0, 0, zt + 0.05, 0.07, 1, 14); cz(S["gold_s"], 0, 0, zt, zt + 0.62, 0.012, 0.004, 6)
    tube(S["gold"], (-0.2, 0, zt + 0.3), (0.2, 0, zt + 0.3), 0.008, 5); plate(S["gold"], [(0.2, zt + 0.36), (0.34, zt + 0.3), (0.2, zt + 0.24)]); plate(S["gold"], [(-0.2, zt + 0.3), (-0.32, zt + 0.38), (-0.32, zt + 0.22)])
    # the lamp head: a barrel of stacked glass rings in a brass cage, a bullseye lens to +x and -x
    cz(H["brass_s"], 0, 0, -0.34, -0.28, 0.24, 0.24, 24); cz(H["brass_s"], 0, 0, 0.28, 0.33, 0.24, 0.2, 24)
    for k in range(7): cz(H["lamp_s"], 0, 0, -0.27 + k * 0.078, -0.21 + k * 0.078, 0.2 - 0.012 * abs(k - 3), 0.2 - 0.012 * abs(k - 3), 24)
    cz(H["lamp_s"], 0, 0, -0.28, 0.28, 0.1, 0.1, 16)
    for k, M in around(6, 30):
        with xf(None, M): cz(H["brass_s"], 0.22, 0, -0.28, 0.28, 0.012, 0.012, 6)
    for q in (1, -1): cx(H["brass_s"], q * 0.18, q * 0.25, 0, 0, 0.15, 0.15, 20); cx(H["lamp_s"], q * 0.2, q * 0.285, 0, 0, 0.125, 0.07, 20)
    return {"lamp": (0, 0, zl + 0.64), "top": zt + 0.62, "ray": 0.2}

# ---------------- C: the scanner mast (steel lattice, ring decks, a great dish, light rings; the core tower's family) ----------------
def tower_C(S, H):
    z0 = islet(S)
    ring8(S["conc"], z0 - 0.06, z0 + 0.2, 1.05, 1.02, 6); ring8(S["steel"], z0 + 0.2, z0 + 0.24, 0.98, 0.98, 6)
    zc = 4.6
    # three lattice legs: two chords each, zigzag braces, a foot plate with bolts
    for k, M in around(3, 30):
        with xf(None, M):
            fa, fb, top = (0.92, -0.16, z0 + 0.24), (0.92, 0.16, z0 + 0.24), (0.24, 0, zc)
            ta, tb = (0.24, -0.06, zc), (0.24, 0.06, zc)
            tube(S["steel_s"], fa, ta, 0.032, 10); tube(S["steel_s"], fb, tb, 0.032, 10)
            n = 9
            for q in range(n):
                u0, u1 = q / n, (q + 1) / n; pa = [fa[j] + (ta[j] - fa[j]) * u0 for j in range(3)]; pb = [fb[j] + (tb[j] - fb[j]) * u1 for j in range(3)]; pa1 = [fa[j] + (ta[j] - fa[j]) * u1 for j in range(3)]
                tube(S["steel"], pa, pb, 0.014, 6); tube(S["steel"], pb, pa1, 0.012, 6)
            bx(S["steel"], 0.8, 1.02, -0.24, 0.24, z0 + 0.2, z0 + 0.26)
            for (px, py) in ((0.84, -0.2), (0.84, 0.2), (0.98, -0.2), (0.98, 0.2)): cz(S["dark"], px, py, z0 + 0.26, z0 + 0.29, 0.016, 0.016, 6)
            tube(S["steel"], (0.6, 0, 2.2), (0.19, 0, 2.2), 0.016, 6); tube(S["steel"], (0.42, 0, 3.4), (0.19, 0, 3.4), 0.014, 6)
            # a cable stay from the top deck to a rock anchor
            tube(S["dark"], (0.74, 0, 6.42), (1.3, 0, 0.5), 0.006, 4)
    # the core: a steel tube with four light strips, collars, a ladder
    cz(S["core_s"], 0, 0, z0 + 0.2, 7.3, 0.2, 0.17, 24)
    for k, M in around(4, 45):
        with xf(None, M): bx(S["glow"], 0.172, 0.205, -0.012, 0.012, z0 + 0.6, 7.1)
    for z in (1.6, 2.2, 3.4, 4.0, 5.4, 6.0, 7.0): cz(S["steel_s"], 0, 0, z, z + 0.06, 0.225, 0.225, 24)
    with xf(None, RZd(90)):
        for q in (-1, 1): tube(S["steel"], (0.24, q * 0.06, z0 + 0.3), (0.2, q * 0.06, 7.2), 0.008, 5)
        for k in range(46): tube(S["steel"], (0.24 - 0.04 * k / 46, -0.06, z0 + 0.4 + k * 0.148), (0.24 - 0.04 * k / 46, 0.06, z0 + 0.4 + k * 0.148), 0.006, 4)
    # three ring decks: a grated floor, a rim, a railing, struts to the core
    for (z, r, n) in ((3.0, 0.72, 18), (zc + 0.25, 0.62, 16), (6.4, 0.78, 20)):
        cz(S["grate"], 0, 0, z, z + 0.025, r, r, 40); cz(S["steel_s"], 0, 0, z - 0.03, z + 0.035, r + 0.02, r + 0.02, 40); cz(S["core_s"], 0, 0, z - 0.035, z, r - 0.06, r - 0.06, 40)
        rail(S, r - 0.01, z + 0.025, 0.2, n, post="steel", top="steel_s", bar=0.008)
        for k, M in around(6, 0):
            with xf(None, M): tube(S["steel"], (r - 0.04, 0, z - 0.02), (0.2, 0, z - 0.34), 0.012, 6)
    # gear on the middle deck: three small dishes, equipment boxes with lights; whip antennas on the top deck
    for k, M in around(3, 90):
        with xf(None, M @ T3(0.5, 0, zc + 0.55) @ Matrix.Rotation(math.radians(-15), 4, "Y")):
            revolve(S["white_s"], [(0, 0.0), (0.09, 0.02), (0.16, 0.07), (0.165, 0.075), (0.09, 0.035), (0, 0.02)], 24) if False else None
            with xf(None, Matrix.Rotation(math.radians(90), 4, "Y")): revolve(S["white_s"], [(0, 0.0), (0.09, 0.02), (0.16, 0.07), (0.165, 0.08), (0.09, 0.035), (0, 0.02)], 24); cz(S["steel"], 0, 0, 0.02, 0.14, 0.008, 0.008, 5); orb(S["glow_s"], 0, 0, 0.15, 0.018, 1, 8)
            tube(S["steel"], (0, 0, 0), (-0.12, 0, -0.26), 0.012, 6)
    for k, M in around(3, 30):
        with xf(None, M): bx(S["box"], 0.3, 0.5, -0.1, 0.1, zc + 0.275, zc + 0.47); bx(S["glow"], 0.5, 0.505, -0.07, -0.03, zc + 0.36, zc + 0.42); bx(S["warn"], 0.5, 0.505, 0.03, 0.07, zc + 0.36, zc + 0.42); bx(S["steel"], 0.31, 0.49, -0.09, 0.09, zc + 0.47, zc + 0.485)
    for k, M in around(8, 10):
        with xf(None, M): cz(S["steel_s"], 0.7, 0, 6.42, 7.25 + 0.2 * (k % 2), 0.008, 0.003, 5); orb(S["warn_s"] if k % 4 == 0 else S["glow_s"], 0.7, 0, 7.26 + 0.2 * (k % 2), 0.016, 1, 8)
    # two tilted solar panels on the pad
    for a in (150, 270):
        with xf(None, RZd(a) @ T3(0.62, 0, z0 + 0.24)):
            tube(S["steel"], (0, 0, 0), (0, 0, 0.22), 0.016, 6)
            with xf(None, T3(0, 0, 0.26) @ Matrix.Rotation(math.radians(-28), 4, "Y")):
                bx(S["solar"], -0.2, 0.2, -0.3, 0.3, -0.008, 0.008); bx(S["steel"], -0.21, 0.21, -0.31, 0.31, -0.014, -0.008)
                for q in range(1, 4): bx(S["steel"], -0.2, 0.2, -0.3 + q * 0.15 - 0.004, -0.3 + q * 0.15 + 0.004, 0.008, 0.011)
                bx(S["steel"], -0.004, 0.004, -0.3, 0.3, 0.008, 0.011)
    # above the dish: a yoke post, three light rings, a spike with a red beacon
    zh = 7.62
    cz(S["steel_s"], 0, 0, 7.3, 7.36, 0.26, 0.26, 24)
    for (z, R) in ((8.5, 0.5), (8.85, 0.36), (9.15, 0.22)):
        with xf(None, T3(0, 0, z)): htorus(S["glow_s"], R, 0.018, 72, 8)
        for k, M in around(3, 60):
            with xf(None, M): tube(S["steel"], (R, 0, z), (0.02, 0, z + 0.12), 0.006, 4)
    cz(S["steel_s"], 0, 0, 8.3, 9.75, 0.03, 0.008, 8); orb(S["warn_s"], 0, 0, 9.78, 0.04, 1, 12)
    # the lamp head: a yoke that turns, a great dish tilted down a little, a feed horn with a lit tip, a counterweight
    cz(H["steel_s"], 0, 0, -0.26, -0.2, 0.22, 0.22, 24); cz(H["steel_s"], 0, 0, -0.2, 0.66, 0.045, 0.045, 12)
    for q in (-1, 1): tube(H["steel_s"], (0, q * 0.05, -0.2), (0.0, q * 0.34, 0.0), 0.03, 8); tube(H["steel_s"], (0, q * 0.34, 0.0), (0.08, q * 0.34, 0.12), 0.03, 8)
    with xf(None, T3(0.1, 0, 0.1) @ Matrix.Rotation(math.radians(90 + 12), 4, "Y")):
        revolve(H["white_s"], [(0, 0.0), (0.2, 0.012), (0.4, 0.05), (0.6, 0.115), (0.74, 0.18), (0.75, 0.195), (0.6, 0.135), (0.4, 0.07), (0.2, 0.03), (0, 0.02)], 48)
        with xf(None, T3(0, 0, 0.19)): htorus(H["steel_s"], 0.745, 0.012, 64, 6)
        for k, M in around(3, 0):
            with xf(None, M): tube(H["steel"], (0.5, 0, 0.09), (0.03, 0, 0.5), 0.01, 5)
        cz(H["steel_s"], 0, 0, 0.44, 0.56, 0.05, 0.035, 12); orb(H["lamp_s"], 0, 0, 0.44, 0.05, 1, 12)
        for k, M in around(12, 0):
            with xf(None, M): tube(H["steel"], (0.08, 0, -0.005), (0.74, 0, 0.17), 0.007, 4)
        cz(H["core_s"], 0, 0, -0.14, 0.0, 0.14, 0.1, 16)
    bx(H["core"], -0.34, -0.14, -0.12, 0.12, -0.06, 0.14)
    return {"lamp": (0, 0, zh), "top": 9.82, "ray": 0.3}

TOWERS = {"A": tower_A, "B": tower_B, "C": tower_C}
def tower_mats(tag):
    m = lambda n, c, r=0.6, me=0.0, em=None: mat("ux%s-%s" % (tag, n), c, r, me, em)
    mm = {"rock": m("rock", "#8f8778", 0.95), "grass": m("grass", "#9ccc78", 0.9), "wood": m("wood", "#8a6844", 0.8), "wood2": m("wood2", "#a98558", 0.8), "boat": m("boat", "#c0392b", 0.4),
          "stone": m("stone", "#cdbb9c", 0.85), "trim": m("trim", "#a8967a", 0.7, 0.1), "gold": m("gold", "#e2b64a", 0.28, 0.9), "roof": m("roof", "#3d4a6b", 0.4, 0.3), "dark": m("dark", "#22252b", 0.6, 0.3),
          "win": m("win", "#ffd27a", 0.3, 0, "#ffd27a"), "iron": m("iron", "#2a2c31", 0.4, 0.8), "brass": m("brass", "#c08a3a", 0.3, 0.85), "banner": m("banner", "#3a6ea8", 0.8), "lamp": m("lamp", "#fff2c0", 0.1, 0, "#fff0b0"),
          "white": m("white", "#f4f2ee", 0.35), "teal": m("teal", "#2f8f8a", 0.45), "door": m("door", "#5a3a1e", 0.6), "lampglass": m("lampglass", "#9fd2f0", 0.05, 0.1), "lens": m("lens", "#bfe6ff", 0.05, 0.2, "#bfe6ff"),
          "conc": m("conc", "#b9b4aa", 0.9), "steel": m("steel", "#cfd3d6", 0.35, 0.7), "core": m("core", "#3a3f48", 0.45, 0.6), "grate": m("grate", "#5a6068", 0.6, 0.6), "glow": m("glow", "#7fe6ff", 0.2, 0, "#7fe6ff"),
          "box": m("box", "#e9e4d8", 0.5, 0.1), "warn": m("warn", "#ff4030", 0.3, 0, "#ff3020"), "solar": m("solar", "#1d2b48", 0.15, 0.3)}
    for k, e in (("win", 0.8), ("lamp", 2.6), ("lens", 1.0), ("glow", 1.6), ("warn", 2.0)): mm[k].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = e
    S = {k: Mesh("%s-%s" % (tag, k), v) for k, v in mm.items()}
    for k in ("rock", "grass", "boat", "stone", "gold", "roof", "iron", "brass", "lamp", "white", "teal", "lens", "steel", "core", "glow", "warn"): S[k + "_s"] = Mesh("%s-%s_s" % (tag, k), mm[k])
    return S
def build_tower(kind):
    """The tower under one root: the fixed part and the lamp head (built at the origin, emitter to +x)."""
    S = tower_mats("tw"); H = tower_mats("hd"); info = TOWERS[kind](S, H)
    root = bpy.data.objects.new("uxhall-" + kind, None); bpy.context.scene.collection.objects.link(root); body, head, tris = [], [], 0
    for D, lst in ((S, body), (H, head)):
        for k, m in D.items():
            if not len(m.bm.faces): m.bm.free(); continue
            bmesh.ops.recalc_face_normals(m.bm, faces=m.bm.faces[:]); tris += sum(len(f.verts) - 2 for f in m.bm.faces)
            o = m.done(root)
            if k.endswith("_s"): o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
            lst.append(o)
    info["triangles"] = tris
    return body, head, info
