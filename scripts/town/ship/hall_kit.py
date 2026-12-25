# The great hall of the Report mothership, for our engine (the owner, 2026-12-24: "Need a new hall for the mothership which
# is very big. Each agent avatar is the project name inside this hall, the leader will be the main interact agent which
# user can ask this leader to get the report from other projects."; 2026-12-25: "The hall inside the ship, the Report tag,
# tap and fly-in on the ship" / "do it"). The ship is cut open at its deck and the hall stands where its cathedral stood:
# a plinth on the deck, a marble floor, four walls the page can draw whole or low (the ones nearest the camera are low,
# as in a house), a dais with the leader's command desk under a rose window, a bay per project along both long walls (a
# window, a floor pad and a banner the page tints in the project's colour), a map table of light in the middle.
# Hall space: x along the ship (dais at +x, door at -x), z up, origin on the floor's middle.
# Exec'd after ship_kit.py and ship_kit2.py (their helpers build through the current matrix).
HALL1 = dict(HX=6.4, HY=2.5, WH=2.8, LOW=0.28, T=0.18, PL=0.75, NB=8, PK=1.4, TX=-0.6, AT=[-1.85, 0.0, 1.75], CUT=1.73, DAIS=True, YAW=0.0)
# The second hall (the owner, 2026-12-25: "The ship at the twin tower and the bell when zoom in the hall got disrupted display
# and it is emptied with white stripe like the broken old TV." / "This is not good, use it at the second hall to display the
# multiple projects"; his pick "C. Split over both halls"): it stands on the foot of the stern citadel (the twin towers, x
# -24.15 to -12.75, half width 2.7 and its corner towers to 2.92), so it is a little wider than hall 1 and its plinth takes
# the whole foot in; no dais (the Report leader stays in hall 1), bays down its whole length, the map table in its middle;
# turned half round, so its door looks at hall 1's door.
HALL2 = dict(HALL1, HY=2.75, TX=0.0, AT=[-18.55, 0.0, 1.75], DAIS=False, YAW=math.pi)
HALL = dict(HALL1)
def hall_set(d):
    HALL.clear(); HALL.update(d)

def hall_bays():
    """The x of each bay's window (bay 0 nearest the dais) and the bay pitch."""
    HX = HALL["HX"]; x1 = HX - (3.15 if HALL["DAIS"] else 1.0); x0 = -HX + 1.0; n = HALL["NB"]; p = (x1 - x0) / (n - 1)
    return [x1 - k * p for k in range(n)], p
def hall_pillars():
    xs, p = hall_bays(); return [xs[0] + p / 2] + [x - p / 2 for x in xs]

def hall_mats(tag):
    S = materials2("W", True, tag)
    def mk(k, col, r=0.6, me=0.0, em=None, st=2.0):
        m = mat("hall-" + k, col, r, me, em)
        if em: m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = st
        S[k] = Mesh(tag + "-" + k, m); return m
    mk("tA", "#23262e", 0.25, 0.2); mk("tB", "#e9e0cc", 0.3, 0.1); mk("carpet", "#7a1818", 0.9); mk("wood", "#3b2a20", 0.55)
    c = mk("cyan", "#7fe6ff", 0.2, 0, "#7fe6ff", 4.0); S["cyan_s"] = Mesh(tag + "-cyan_s", c)
    f = mk("fire", "#ffb347", 0.2, 0, "#ffa030", 6.0); S["fire_s"] = Mesh(tag + "-fire_s", f)
    mk("holo", "#14323c", 0.15, 0.3, "#1c6a80", 1.0)
    mk("pane", "#ffffff", 0.3, 0, "#ffffff", 2.4); mk("padw", "#ffffff", 0.4, 0, "#ffffff", 1.3); mk("cloth", "#ffffff", 0.85)
    return S

def hall_done(S, root):
    objs = []; seen = set(); tris = 0
    for k, m in S.items():
        if id(m) in seen: continue
        seen.add(id(m))
        if not len(m.bm.faces): m.bm.free(); continue
        bmesh.ops.recalc_face_normals(m.bm, faces=m.bm.faces[:]); tris += sum(len(f.verts) - 2 for f in m.bm.faces)
        o = m.done(root)
        if k.endswith("_s"): o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
        objs.append(o)
    return objs, tris

def lancet_y(m, x, y0, y1, z0, z1, hw):
    """A pointed window in a wall along x: a tall pane and its pointed head, y0 to y1 deep."""
    bx(m, x - hw, x + hw, y0, y1, z0, z1)
    madd(m, [(x - hw, y0, z1), (x + hw, y0, z1), (x, y0, z1 + 1.5 * hw), (x - hw, y1, z1), (x + hw, y1, z1), (x, y1, z1 + 1.5 * hw)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
def prism_x(m, x0, x1, hw, z, h):
    """A gable end: a triangle hw wide each side of y = 0, from z up to z + h, x0 to x1 thick."""
    madd(m, [(x0, -hw, z), (x0, hw, z), (x0, 0, z + h), (x1, -hw, z), (x1, hw, z), (x1, 0, z + h)], [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)])
def ring_flat(m, r0, r1, z, seg=64):
    for q in range(seg):
        a0, a1 = q * 2 * math.pi / seg, (q + 1) * 2 * math.pi / seg
        madd(m, [(r0 * math.cos(a0), r0 * math.sin(a0), z), (r1 * math.cos(a0), r1 * math.sin(a0), z), (r1 * math.cos(a1), r1 * math.sin(a1), z), (r0 * math.cos(a1), r0 * math.sin(a1), z)], [(0, 1, 2, 3)])
def brazier(S, x, y, z, h=0.42, k=1.0):
    cz(S["gold_s"], x, y, z, z + 0.035 * k, 0.085 * k, 0.06 * k, 24); cz(S["gold_s"], x, y, z + 0.035 * k, z + h, 0.016 * k, 0.016 * k, 12)
    cz(S["gold_s"], x, y, z + h * 0.5, z + h * 0.5 + 0.02, 0.03 * k, 0.03 * k, 12); cz(S["gold_s"], x, y, z + h, z + h + 0.07 * k, 0.035 * k, 0.09 * k, 24)
    orb(S["fire_s"], x, y, z + h + 0.085 * k, 0.06 * k, 0.9, 16)

def hall_base(S):
    """All that is always drawn: the plinth on the deck, the floor, the low walls, the dais, the map table, the bays' stands."""
    HX, HY, WH, LOW, T, PL, TX = (HALL[k] for k in ("HX", "HY", "WH", "LOW", "T", "PL", "TX")); xs, p = hall_bays(); O = T + 0.06
    # the plinth: stone on the deck, a dark course, a gold band, an arcade of lit lancets on every face, a pier under each pillar
    bx(S["stone"], -HX - O, HX + O, -HY - O, HY + O, -PL, -0.03); bx(S["trim"], -HX - O - 0.04, HX + O + 0.04, -HY - O - 0.04, HY + O + 0.04, -PL, -PL + 0.08)
    bx(S["gold"], -HX - O - 0.03, HX + O + 0.03, -HY - O - 0.03, HY + O + 0.03, -0.1, -0.03)
    for s in (-1, 1):
        arcade(S, -HX - T, HX + T, s * (HY + O), -PL + 0.08, PL - 0.2, s, 0.52); arcade_end(S, s * (HX + O), -HY - T, HY + T, -PL + 0.08, PL - 0.2, s, 0.52)
        for xp in hall_pillars(): bx(S["stone"], xp - 0.11, xp + 0.11, s * (HY + O), s * (HY + O + 0.13), -PL, -0.1); bx(S["gold"], xp - 0.13, xp + 0.13, s * (HY + O), s * (HY + O + 0.15), -0.1, -0.03)
    # the steps from the deck up to the door
    for k in range(4): bx(S["stone"], -HX - O - 0.22 * (k + 1), -HX - O - 0.22 * k, -0.95, 0.95, -PL, -0.03 - (k + 1) * (PL - 0.03) / 5); bx(S["gold"], -HX - O - 0.22 * (k + 1), -HX - O - 0.22 * (k + 1) + 0.02, -0.95, 0.95, -0.03 - (k + 1) * (PL - 0.03) / 5 - 0.012, -0.03 - (k + 1) * (PL - 0.03) / 5 + 0.003)
    # the floor: marble in two colours, gold lines, the carpet from the door to the dais
    nx, ny = 32, 12; tx, ty = 2 * HX / nx, 2 * HY / ny
    for i in range(nx):
        for j in range(ny): bx(S["tA" if (i + j) % 2 else "tB"], -HX + i * tx, -HX + (i + 1) * tx, -HY + j * ty, -HY + (j + 1) * ty, -0.03, 0.0)
    DA = HALL["DAIS"]; GE = HX - 2.9 if DA else HX - 0.3
    for s in (-1, 1): bx(S["gold"], -HX + 0.3, GE, s * (HY - 1.45) - 0.02, s * (HY - 1.45) + 0.02, 0, 0.004); bx(S["gold"], -HX + 0.3, GE, s * 0.62 - 0.03, s * 0.62 + 0.03, 0, 0.016)
    bx(S["carpet"], -HX, HX - 2.75 if DA else HX - 0.25, -0.6, 0.6, 0, 0.012)
    # the low walls all round (the door's gap at -x), a gold cap; a base under every pillar
    for s in (-1, 1):
        bx(S["stone"], -HX - T, HX + T, s * HY, s * (HY + T), 0, LOW); bx(S["gold"], -HX - T - 0.015, HX + T + 0.015, s * HY - 0.015 * s, s * (HY + T + 0.015), LOW, LOW + 0.035)
        bx(S["stone"], -HX - T, -HX, s * 0.8, s * HY, 0, LOW); bx(S["gold"], -HX - T - 0.015, -HX + 0.015, s * 0.8, s * HY, LOW, LOW + 0.035)
        for xp in hall_pillars(): bx(S["trim"], xp - 0.14, xp + 0.14, s * (HY - 0.28), s * HY, 0, 0.16); bx(S["gold"], xp - 0.15, xp + 0.15, s * (HY - 0.29), s * HY, 0.16, 0.19)
        cz(S["gold_s"], -HX - T / 2, s * 0.8, 0, 0.62, 0.05, 0.04, 16); orb(S["fire_s"], -HX - T / 2, s * 0.8, 0.68, 0.06, 1.0, 16)
    bx(S["stone"], HX, HX + T, -HY, HY, 0, LOW); bx(S["gold"], HX - 0.015, HX + T + 0.015, -HY, HY, LOW, LOW + 0.035)
    # the dais: three steps, the command desk with its screens, the leader's reading stand, braziers, two gold figures
    D0 = HX - 2.75
    for k in range(3 if DA else 0):
        bx(S["stone"], D0 + 0.22 * k, HX, -(2.05 - 0.16 * k), 2.05 - 0.16 * k, 0.09 * k, 0.09 * (k + 1))
        bx(S["gold"], D0 + 0.22 * k, D0 + 0.22 * k + 0.02, -(2.05 - 0.16 * k), 2.05 - 0.16 * k, 0.09 * (k + 1) - 0.014, 0.09 * (k + 1) + 0.003)
    DZ = 0.27
    if DA: hall_dais(S, HX, D0, DZ)
    for s in (-1, 1):
        if DA: statue(S, D0 + 0.2, s * 2.22, 0, 1.5, 180)
        statue(S, -HX + 0.5, s * 1.25, 0, 1.4, 0)
    hall_mid(S)

def hall_dais(S, HX, D0, DZ):
    """The dais' furniture: the carpet, the command desk with its screens, the leader's reading stand, braziers."""
    bx(S["carpet"], D0 + 0.66, HX - 1.1, -0.6, 0.6, DZ, DZ + 0.01)
    bx(S["dark"], HX - 0.95, HX - 0.5, -1.15, 1.15, DZ, DZ + 0.62); bx(S["gold"], HX - 0.98, HX - 0.47, -1.18, 1.18, DZ + 0.62, DZ + 0.66); bx(S["gold"], HX - 0.97, HX - 0.48, -1.17, 1.17, DZ, DZ + 0.05)
    for k in range(7): bx(S["cyan"], HX - 0.962, HX - 0.95, -1.02 + 0.3 * k, -1.02 + 0.3 * k + 0.24, DZ + 0.16, DZ + 0.52)
    for k in range(8): bx(S["gold"], HX - 0.965, HX - 0.95, -1.065 + 0.3 * k, -1.035 + 0.3 * k, DZ + 0.05, DZ + 0.62)
    with xf(None, T3(D0 + 0.95, 0.42, DZ)):
        cz(S["gold_s"], 0, 0, 0, 0.03, 0.07, 0.045, 16); cz(S["gold_s"], 0, 0, 0.03, 0.5, 0.02, 0.02, 12)
        with xf(None, T3(0, 0, 0.52) @ Matrix.Rotation(math.radians(-28), 4, "Y")): bx(S["dark"], -0.1, 0.1, -0.14, 0.14, -0.01, 0.01); bx(S["cyan"], -0.08, 0.08, -0.12, 0.12, 0.01, 0.014)
    for s in (-1, 1):
        brazier(S, HX - 0.45, s * 1.75, DZ, 0.95, 1.5); brazier(S, D0 + 0.8, s * 1.6, DZ, 0.6, 1.2)

def hall_mid(S):
    """The map table, the braziers down the carpet and every bay's ring and reading stand."""
    HX, HY, TX = (HALL[k] for k in ("HX", "HY", "TX")); xs, p = hall_bays()
    # the map table: an iron drum, a gold rim, a dark glass top with rings of light, a globe of light; a gold compass in the floor
    with xf(None, T3(TX, 0, 0)):
        cz(S["iron_s"], 0, 0, 0, 0.2, 0.62, 0.7, 64); cz(S["gold_s"], 0, 0, 0.2, 0.24, 0.76, 0.76, 64); cz(S["holo"], 0, 0, 0.24, 0.248, 0.7, 0.7, 64)
        for k in range(16):
            with xf(None, RZd(k * 22.5)): bx(S["gold"], 0.6, 0.7, -0.02, 0.02, 0.02, 0.2)
        ring_flat(S["cyan"], 0.56, 0.585, 0.25); ring_flat(S["cyan"], 0.24, 0.252, 0.25); cz(S["cyan_s"], 0, 0, 0.248, 0.31, 0.04, 0.025, 16); orb(S["cyan_s"], 0, 0, 0.42, 0.11, 1.0, 32)
        ring_flat(S["gold"], 1.08, 1.13, 0.003, 96); ring_flat(S["gold"], 1.28, 1.3, 0.003, 96)
        for q in range(16):
            a = q * math.pi / 8; L = 0.3 if q % 2 else 0.6; c, sn = math.cos(a), math.sin(a)
            if abs(sn) < 0.5 and L > 0.5: L = 0.34
            madd(S["gold"], [(1.13 * c - 0.045 * sn, 1.13 * sn + 0.045 * c, 0.004), (1.13 * c + 0.045 * sn, 1.13 * sn - 0.045 * c, 0.004), ((1.13 + L) * c, (1.13 + L) * sn, 0.004)], [(0, 1, 2)])
    for s in (-1, 1):
        for x in ((-5.3, -3.9, -2.5, 1.2, 2.6) if HALL["DAIS"] else (-5.3, -3.9, -2.5, 2.5, 3.9, 5.3)): brazier(S, x, s * 0.86, 0)
    # every bay: a gold ring round the floor pad, a reading stand on the door side of it
    for s in (-1, 1):
        for xb in xs:
            yp = s * (HY - 0.85); cz(S["gold_s"], xb, yp, 0, 0.008, 0.37, 0.37, 48); cz(S["dark"], xb, yp, 0.008, 0.0095, 0.315, 0.315, 48)
            with xf(None, T3(xb - 0.46, s * (HY - 0.62), 0)):
                cz(S["gold_s"], 0, 0, 0, 0.025, 0.06, 0.04, 16); cz(S["gold_s"], 0, 0, 0.025, 0.4, 0.016, 0.016, 12)
                with xf(None, T3(0, 0, 0.42) @ Matrix.Rotation(math.radians(s * 28), 4, "X")): bx(S["dark"], -0.11, 0.11, -0.08, 0.08, -0.008, 0.008); bx(S["cyan"], -0.095, 0.095, -0.065, 0.065, 0.008, 0.011)

def hall_wall_long(S, s):
    """The long wall at y = s * HY, whole: stone from the low wall up, a window frame per bay, a pillar between bays with a
    lantern on a bracket, a gold cornice, battlements and finials; piers on its outer face."""
    HX, HY, WH, LOW, T = (HALL[k] for k in ("HX", "HY", "WH", "LOW", "T")); xs, p = hall_bays(); Z0 = LOW + 0.035
    y0, y1 = s * HY, s * (HY + T); o = lambda d: y0 - s * d; lo2 = lambda a, b: (min(a, b), max(a, b))
    bx(S["stone"], -HX - T, HX + T, y0, y1, Z0, WH); bx(S["trim"], -HX, HX, o(0), o(0.04), Z0, 0.6); bx(S["gold"], -HX, HX, o(0), o(0.05), 0.6, 0.64)
    bx(S["gold"], -HX - T - 0.03, HX + T + 0.03, o(0.08), y1 + s * 0.05, WH, WH + 0.07); crenel(S, -HX - T, HX + T, min(y0, y1), max(y0, y1), WH + 0.07, 0.34, 0.11)
    bx(S["trim"], -HX - T, HX + T, y1, y1 + s * 0.03, Z0, 0.5); bx(S["gold"], -HX - T, HX + T, y1, y1 + s * 0.04, 2.3, 2.36)
    for xb in xs:
        a, b = lo2(o(0), o(0.012)); bx(S["dark"], xb - 0.28, xb + 0.28, a, b, 0.8, 2.12); madd(S["dark"], [(xb - 0.28, a, 2.12), (xb + 0.28, a, 2.12), (xb, a, 2.56), (xb - 0.28, b, 2.12), (xb + 0.28, b, 2.12), (xb, b, 2.56)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
        a, b = lo2(o(0), o(0.035))
        for q in (-1, 1): bx(S["gold"], xb + q * 0.28 - 0.018, xb + q * 0.28 + 0.018, a, b, 0.78, 2.12); cz(S["stone_s"], xb + q * 0.34, o(0.03), 0.64, 2.12, 0.026, 0.022, 12)
        bx(S["gold"], xb - 0.32, xb + 0.32, o(0), o(0.05), 0.74, 0.8)
        barxz(S["gold"], xb - 0.3, 2.12, xb, 2.6, a, b, 0.036); barxz(S["gold"], xb, 2.6, xb + 0.3, 2.12, a, b, 0.036); orb(S["gold_s"], xb, o(0.02), 2.64, 0.035, 1.0, 12)
        a, b = lo2(o(0.02), o(0.03)); bx(S["gold"], xb - 0.008, xb + 0.008, a, b, 0.9, 2.05); bx(S["gold"], xb - 0.2, xb + 0.2, a, b, 1.5, 1.516)
    for xp in hall_pillars():
        cz(S["stone_s"], xp, o(0.14), 0.19, WH - 0.24, 0.085, 0.074, 24)
        for q in (-1, 1): cz(S["stone_s"], xp + q * 0.085, o(0.2), 0.19, WH - 0.24, 0.022, 0.02, 12)
        cz(S["gold_s"], xp, o(0.14), WH - 0.24, WH - 0.12, 0.08, 0.135, 24); bx(S["gold"], xp - 0.15, xp + 0.15, *lo2(o(0), o(0.29)), WH - 0.12, WH - 0.07)
        cz(S["gold_s"], xp, o(0.14), 1.02, 1.06, 0.095, 0.095, 24)
        bx(S["iron"], xp - 0.012, xp + 0.012, *lo2(o(0.2), o(0.48)), 2.3, 2.325); lantern(S, xp, o(0.46), 2.3, 0.06, 0.22)
        cz(S["gold_s"], xp, s * (HY + T / 2), WH + 0.07, WH + 0.5, 0.05, 0.0, 8); orb(S["gold_s"], xp, s * (HY + T / 2), WH + 0.52, 0.035, 1.0, 12)
        a, b = lo2(y1, y1 + s * 0.14); bx(S["stone"], xp - 0.1, xp + 0.1, a, b, Z0, WH - 0.35)
        madd(S["trim"], [(xp - 0.1, y1, WH - 0.35), (xp + 0.1, y1, WH - 0.35), (xp + 0.1, y1 + s * 0.14, WH - 0.35), (xp - 0.1, y1 + s * 0.14, WH - 0.35), (xp - 0.1, y1, WH - 0.15), (xp + 0.1, y1, WH - 0.15)], [(0, 1, 2, 3), (4, 5, 1, 0), (3, 2, 5, 4), (0, 3, 4), (1, 5, 2)])

def hall_wall_E(S):
    """The head wall behind the dais (x = HX): a tall gable with the rose window, organ pipes on both sides of it, three spires."""
    HX, HY, WH, LOW, T = (HALL[k] for k in ("HX", "HY", "WH", "LOW", "T")); Z0 = LOW + 0.035; x0, x1 = HX, HX + T
    bx(S["stone"], x0, x1, -HY - T, HY + T, Z0, WH); bx(S["stone"], x0, x1, -1.7, 1.7, WH, 3.55); prism_x(S["stone"], x0, x1, 1.7, 3.55, 1.05)
    bx(S["trim"], x0 - 0.04, x0, -HY, HY, Z0, 0.6); bx(S["gold"], x0 - 0.05, x0, -HY, HY, 0.6, 0.64)
    for s in (-1, 1):
        bx(S["gold"], x0 - 0.08, x1 + 0.05, s * 1.7, s * (HY + T + 0.03), WH, WH + 0.07)
        with xf(None, T3(0, 0, 0) @ RZd(90)): barxz(S["gold"], s * 1.78, 3.5, 0, 4.66, -x1 - 0.05, -x0 + 0.06, 0.08)
        spire2(S, x0 + T / 2, s * 1.7, 3.55, 0.2, 0.7, 1.1)
        for k in range(8): cz(S["brass_s"], x0 - 0.1, s * (1.12 + 0.105 * k), 0.95, 3.2 - 0.17 * k - 0.07 * (k % 2), 0.044, 0.044, 16); cz(S["dark"], x0 - 0.1, s * (1.12 + 0.105 * k), 3.2 - 0.17 * k - 0.07 * (k % 2), 3.2 - 0.17 * k - 0.07 * (k % 2) + 0.004, 0.03, 0.03, 12)
        bx(S["dark"], x0 - 0.2, x0, s * 1.02, s * 1.98, 0.64, 0.95); bx(S["gold"], x0 - 0.22, x0, s * 1.0, s * 2.0, 0.95, 0.99)
        bx(S["dark"], x0 - 0.012, x0, s * 2.24 - 0.16, s * 2.24 + 0.16, 0.85, 2.2); bx(S["win"], x0 - 0.02, x0 - 0.012, s * 2.24 - 0.1, s * 2.24 + 0.1, 0.95, 2.05)
        for q in (-1, 1): bx(S["gold"], x0 - 0.035, x0, s * 2.24 + q * 0.16 - 0.015, s * 2.24 + q * 0.16 + 0.015, 0.83, 2.22)
        bx(S["gold"], x0 - 0.035, x0, s * 2.24 - 0.18, s * 2.24 + 0.18, 2.2, 2.25)
    spire2(S, x0 + T / 2, 0, 4.55, 0.15, 0.3, 0.95)
    rose(S, x0, 0, 2.5, 0.92, "x", -1)
    for q in range(12):
        with xf(None, T3(x0 - 0.062, 0, 2.5) @ Matrix.Rotation(q * math.pi / 6, 4, "X")): cx(S["gold_s"], 0, -0.03, 0, 0.84, 0.05, 0.05, 12)
    bx(S["gold"], x0 - 0.06, x0, -0.95, 0.95, 3.52, 3.58)

def hall_wall_W(S):
    """The door wall (x = -HX): the great door open in the middle under a gold pointed hood and a small rose, lit arcades on both sides."""
    HX, HY, WH, LOW, T = (HALL[k] for k in ("HX", "HY", "WH", "LOW", "T")); Z0 = LOW + 0.035; x0, x1 = -HX - T, -HX
    for s in (-1, 1):
        a, b = (0.8, HY + T) if s > 0 else (-HY - T, -0.8); bx(S["stone"], x0, x1, a, b, Z0, WH)
        arcade_end(S, x1, min(s * 0.98, s * HY), max(s * 0.98, s * HY), 0.6, 1.5, 1, 0.5)
        bx(S["gold"], x0 - 0.05, x1 + 0.08, a, b, WH, WH + 0.07)
        bx(S["gold"], x0 - 0.02, x1 + 0.05, s * 0.8 - 0.03, s * 0.8 + 0.03, 0, 2.1)
        with xf(None, RZd(90)): barxz(S["gold"], s * 0.86, 2.1, 0, 2.75, HX - 0.06, HX + T + 0.03, 0.06)
        spire2(S, x0 + T / 2, s * 1.2, 3.3, 0.16, 0.5, 0.85)
    bx(S["stone"], x0, x1, -0.8, 0.8, 2.1, WH); bx(S["stone"], x0, x1, -1.2, 1.2, WH, 3.3); prism_x(S["stone"], x0, x1, 1.2, 3.3, 0.7)
    with xf(None, RZd(90)):
        for s in (-1, 1): barxz(S["gold"], s * 1.26, 3.27, 0, 4.05, HX - 0.03, HX + T + 0.03, 0.06)
    rose(S, x1, 0, 2.85, 0.36, "x", 1); crenel(S, x0, x1, 1.2, HY + T, WH + 0.07, 0.34, 0.11); crenel(S, x0, x1, -HY - T, -1.2, WH + 0.07, 0.34, 0.11)

def hall_pane(S):
    """One bay's window glass (white, lit; the page tints it): at the origin in the wall plane y = 0, it looks to -y."""
    lancet_y(S["pane"], 0, -0.02, -0.012, 0.9, 2.05, 0.2); cy(S["pane"], 0, -0.02, -0.012, 2.42, 0.06, 0.06, 24)
def hall_pad(S):
    cz(S["padw"], 0, 0, 0.0095, 0.013, 0.3, 0.3, 48)
def hall_cloth(S):
    """One bay's banner (white cloth; the page tints it): hung on a pillar's front, y = 0 its back, it looks to -y."""
    bx(S["gold"], -0.14, 0.14, -0.03, 0.0, 2.02, 2.05); bx(S["cloth"], -0.115, 0.115, -0.018, -0.008, 1.3, 2.02)
    for q in (-1, 1): madd(S["cloth"], [(0, -0.018, 1.3), (q * 0.115, -0.018, 1.3), (q * 0.115, -0.018, 1.16), (0, -0.008, 1.3), (q * 0.115, -0.008, 1.3), (q * 0.115, -0.008, 1.16)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
    cy(S["gold_s"], 0, -0.03, -0.018, 1.72, 0.055, 0.055, 16); bx(S["gold"], -0.115, 0.115, -0.022, -0.008, 1.34, 1.37)
def hall_blk(S):
    bx(S["padw"], -0.5, 0.5, -0.5, 0.5, 0, 1)
def hall_ring(S):
    """The map table's turning ring of light (the page turns and tilts it)."""
    ring_flat(S["cyan"], 0.3, 0.315, 0, 64)
    for q in range(4):
        with xf(None, RZd(q * 90)): bx(S["cyan"], 0.3, 0.36, -0.006, 0.006, -0.003, 0.003)

def hall_info1():
    """What the page needs: sizes, where each bay's avatar, window and banner stand, the leader's place, the night lamps."""
    HX, HY, WH, T, TX = (HALL[k] for k in ("HX", "HY", "WH", "T", "TX")); xs, p = hall_bays(); slots = []
    for k, xb in enumerate(xs):
        for s in (1, -1): slots.append({"x": xb, "y": s * (HY - 0.85), "face": -s * math.pi / 2, "win": [xb, s * HY, 0 if s > 0 else math.pi], "cloth": [xb - p / 2, s * (HY - 0.225), 0 if s > 0 else math.pi], "side": "N" if s > 0 else "S"})
    lamps = [[x, s * 1.2, 1.9, 3.4, 1.0, 0.86, 0.66, 0.9] for x in (-4.6, -1.6, 1.6) for s in (-1, 1)] + [[HX - 1.7, 0, 2.0, 3.6, 1.0, 0.9, 0.72, 1.0], [TX, 0, 0.9, 2.2, 0.5, 0.9, 1.0, 0.7]]
    return {"hx": HX, "hy": HY, "wh": WH, "t": T, "pk": HALL["PK"], "at": HALL["AT"], "yaw": HALL["YAW"], "cut": HALL["CUT"], "plinth": HALL["PL"], "top": 4.9, "slots": slots,
            "leader": [HX - 1.6, 0.0, 0.27, math.pi], "table": [TX, 0.0, 0.25], "lamps": lamps}
def hall_info():
    """Hall 1's numbers, and hall 2's under "hall2" (the same keys; its meshes are "hall2" and "hall2:wall:N|S|E|W")."""
    hall_set(HALL1); a = hall_info1(); hall_set(HALL2); b = hall_info1(); del b["leader"]; hall_set(HALL1); a["hall2"] = b; return a
