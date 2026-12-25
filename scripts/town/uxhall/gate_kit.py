# The gate hall of the UI/UX Hall watchtower, for our engine (the owner, 2026-12-24: inside "B. One gate per rule", note
# "the UI/UX Hall working unit is the individual app/project which has UI UX, even the dashboard still count as one.";
# he accepted: avatars stand at the gate of their worst wall, an app with 0 wall fails stands in the clear court, apps
# with no measure wait on mats by the door ("A. Waiting mats by the door"); 2026-12-25: "the UI/UX tower and hall is
# not here, apply it", "B. Build and push straight"). The drawing he saw is cc/dashboard/uxhall/gate_hall.py; this is
# the same hall as meshes the page draws: the tower is cut off above its rock and the round hall stands there on a drum.
# Hall space: origin = the floor's middle, z up, the door at 270 degrees (-y), the four wall gates on the far arc.
# Meshes: "uxhall" (floor, drum, dais, rules board, gates, stands, mats, door, fire bowls), "uxhall:wall" (one 36 degree
# piece of the wall, whole, with its window; the page draws it on the far side), "uxhall:low" (the same piece, low: the
# near side), and the parts the page tints in a state's colour, all white: "uxhall:lamp" (a gate's signal lamp and its
# threshold, gate space), "uxhall:slamp" (a stand's lamp, stand space), "uxhall:tile" and "uxhall:tile:s" (the rules
# board's first big and first small tile).
# Exec'd after ship_kit.py, ship_kit2.py, tower_kit.py (their helpers build through the current matrix).
UXH = dict(R=3.3, OUT=3.62, WH=2.15, LOW=0.24, PK=1.55, DOOR=270, SECT=36, GATE_R=2.72, STAND_R=2.86, DRUM=0.85)
UX_WALLS = [("W1", 144), ("W2", 108), ("W3", 72), ("W4", 36)]
UX_STANDS = [("S%d" % (k + 1), 186 + 8.2 * k) for k in range(7)] + [("S%d" % (k + 8), 354 - 9.6 * (5 - k)) for k in range(6)]
RYd = lambda d: Matrix.Rotation(math.radians(d), 4, "Y")

def ux_mats(tag):
    S = {}
    def mk(k, col, r=0.6, me=0.0, em=None, st=2.0, smooth=False):
        m = mat("uxh-" + k, col, r, me, em)
        if em: m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = st
        S[k] = Mesh(tag + "-" + k, m)
        if smooth: S[k + "_s"] = Mesh(tag + "-" + k + "_s", m)
    mk("stone", "#ddd3bf", 0.75, smooth=True); mk("trim", "#8f8672", 0.6, 0.2, smooth=True); mk("tA", "#2b2f3a", 0.25, 0.2); mk("tB", "#e6dcc6", 0.3, 0.1)
    mk("gold", "#e0ae3c", 0.28, 0.9, smooth=True); mk("iron", "#2a2c31", 0.4, 0.8, smooth=True); mk("brass", "#c08a3a", 0.3, 0.85, smooth=True)
    mk("carpet", "#23476b", 0.9); mk("plate", "#1a1d24", 0.35, 0.2); mk("mat", "#59606b", 0.9); mk("court", "#2f9c63", 0.5, 0.1, "#2f9c63", 0.35)
    mk("win", "#ffd27a", 0.3, 0, "#ffd27a", 2.2); mk("fire", "#ffb347", 0.2, 0, "#ffa030", 5.0, smooth=True); mk("banner", "#3a6ea8", 0.8)
    mk("lampw", "#fff2c0", 0.1, 0, "#fff0b0", 4.0, smooth=True); mk("holo", "#14323c", 0.15, 0.3, "#1c6a80", 1.0, smooth=True)
    mk("white", "#ffffff", 0.3, 0, "#ffffff", 2.6, smooth=True); mk("whitef", "#ffffff", 0.35, 0, "#ffffff", 1.6)
    return S

def ux_done(S, root):
    objs = []
    for k, m in S.items():
        if not len(m.bm.faces): m.bm.free(); continue
        bmesh.ops.recalc_face_normals(m.bm, faces=m.bm.faces[:]); o = m.done(root)
        if k.endswith("_s"): o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
        objs.append(o)
    return objs

def arc_quad(m, r0, r1, a0, a1, z):
    """A flat piece of a ring, facing up."""
    madd(m, [(r0 * math.cos(a0), r0 * math.sin(a0), z), (r1 * math.cos(a0), r1 * math.sin(a0), z), (r1 * math.cos(a1), r1 * math.sin(a1), z), (r0 * math.cos(a1), r0 * math.sin(a1), z)], [(0, 1, 2, 3)])
def arc_box(m, r0, r1, a0, a1, z0, z1):
    """A solid piece of a ring."""
    c0, s0, c1, s1 = math.cos(a0), math.sin(a0), math.cos(a1), math.sin(a1)
    madd(m, [(r0 * c0, r0 * s0, z0), (r1 * c0, r1 * s0, z0), (r1 * c1, r1 * s1, z0), (r0 * c1, r0 * s1, z0), (r0 * c0, r0 * s0, z1), (r1 * c0, r1 * s0, z1), (r1 * c1, r1 * s1, z1), (r0 * c1, r0 * s1, z1)],
         [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
def arc_run(m, r0, r1, d0, d1, z0, z1, step=3.0):
    n = max(1, int(round((d1 - d0) / step)))
    for q in range(n): arc_box(m, r0, r1, math.radians(d0 + (d1 - d0) * q / n), math.radians(d0 + (d1 - d0) * (q + 1) / n), z0, z1)

def ux_base(S):
    R, OUT, LOW, DR = UXH["R"], UXH["OUT"], UXH["LOW"], UXH["DRUM"]
    # the drum the hall stands on: it widens from the rock up to the floor, with two trim bands and a gold line
    revolve(S["stone_s"], [(0, -DR), (2.0, -DR), (2.12, -DR + 0.1), (2.5, -0.5), (3.2, -0.2), (OUT, -0.12), (OUT, 0.0), (0, 0.0)], 128)
    arc_run(S["trim_s"], OUT - 0.02, OUT + 0.05, 0, 360, -0.13, -0.05); arc_run(S["gold_s"], OUT - 0.02, OUT + 0.035, 0, 360, -0.05, -0.02)
    for a in range(0, 360, 30):
        with xf(None, RZd(a)): madd(S["trim"], [(2.05, -0.06, -DR), (2.05, 0.06, -DR), (OUT - 0.03, 0.06, -0.14), (OUT - 0.03, -0.06, -0.14), (2.3, -0.06, -DR), (2.3, 0.06, -DR), (OUT + 0.04, 0.06, -0.14), (OUT + 0.04, -0.06, -0.14)],
                                    [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
    # the floor: two rings of dark and light tiles, gold ring inlays, the clear court's green ring, the carpet to the door
    for (r0, r1, n, off) in ((1.45, 2.05, 32, 0), (2.05, 2.62, 32, 1)):
        for q in range(n): arc_quad(S["tA"] if (q + off) % 2 else S["tB"], r0, r1, q * 2 * math.pi / n, (q + 1) * 2 * math.pi / n, 0.008)
    for (r0, r1, key, z) in ((1.4, 1.45, "gold", 0.014), (2.62, 2.67, "gold", 0.014), (0.86, 1.32, "court", 0.01), (0.82, 0.86, "gold", 0.014), (1.32, 1.36, "gold", 0.014)):
        for q in range(96): arc_quad(S[key], r0, r1, q * math.pi / 48, (q + 1) * math.pi / 48, z)
    bx(S["carpet"], -0.26, 0.26, -R, -1.36, 0.016, 0.026)
    for q in (-1, 1): bx(S["gold"], q * 0.26 - 0.015, q * 0.26 + 0.015, -R, -1.36, 0.026, 0.034)
    # the door's piece of the wall, always low: a gap for the door, two posts with a lamp each
    D = UXH["DOOR"]
    for (d0, d1) in ((D - 18, D - 6), (D + 6, D + 18)):
        arc_run(S["stone"], R, R + 0.22, d0, d1, 0, LOW); arc_run(S["trim"], R - 0.03, R + 0.25, d0, d1, 0, 0.1); arc_run(S["gold"], R - 0.02, R + 0.24, d0, d1, LOW, LOW + 0.02)
    for q in (-1, 1):
        with xf(None, RZd(D + q * 7.2)): cz(S["stone_s"], R + 0.11, 0, 0, 0.62, 0.11, 0.09, 20); cz(S["gold_s"], R + 0.11, 0, 0.62, 0.66, 0.12, 0.12, 20); orb(S["lampw_s"], R + 0.11, 0, 0.74, 0.07, 1, 16)
    # standing fire bowls between the gates
    for a in (18, 54, 90, 126, 162):
        with xf(None, RZd(a)): cz(S["iron_s"], R - 0.35, 0, 0, 0.5, 0.03, 0.02, 12); cz(S["brass_s"], R - 0.35, 0, 0.5, 0.58, 0.05, 0.12, 20); orb(S["fire_s"], R - 0.35, 0, 0.6, 0.075, 1.2, 14)
    # the four wall gates: stepped bases, round pillars with gold caps, a pointed arch of two ribs, the name board on the
    # lintel, two banners; the signal lamp and the threshold are "uxhall:lamp"
    for (wid, a) in UX_WALLS:
        with xf(None, RZd(a) @ T3(UXH["GATE_R"], 0, 0)):
            bx(S["trim"], -0.16, 0.16, -0.62, 0.62, 0, 0.04); bx(S["stone"], -0.12, 0.12, -0.58, 0.58, 0.04, 0.07)
            for q in (-1, 1):
                bx(S["stone"], -0.11, 0.11, q * 0.45 - 0.11, q * 0.45 + 0.11, 0.07, 0.2); cz(S["gold_s"], 0, q * 0.45, 0.2, 0.235, 0.095, 0.085, 24)
                cz(S["stone_s"], 0, q * 0.45, 0.235, 1.2, 0.075, 0.066, 24); cz(S["gold_s"], 0, q * 0.45, 1.2, 1.25, 0.07, 0.1, 24); bx(S["stone"], -0.1, 0.1, q * 0.45 - 0.1, q * 0.45 + 0.1, 1.25, 1.3)
                tube(S["stone_s"], (0, q * 0.45, 1.3), (0, 0, 1.86), 0.055, 14); tube(S["gold_s"], (-0.06, q * 0.45, 1.3), (-0.06, 0, 1.86), 0.014, 8)
                bx(S["banner"], -0.105, -0.095, q * 0.45 - 0.07, q * 0.45 + 0.07, 0.55, 1.15)
                madd(S["banner"], [(-0.105, q * 0.45 - 0.07, 0.55), (-0.105, q * 0.45 + 0.07, 0.55), (-0.105, q * 0.45, 0.45), (-0.095, q * 0.45 - 0.07, 0.55), (-0.095, q * 0.45 + 0.07, 0.55), (-0.095, q * 0.45, 0.45)], [(0, 1, 2), (5, 4, 3), (0, 2, 5, 3), (2, 1, 4, 5)])
                tube(S["gold_s"], (-0.1, q * 0.45 - 0.085, 1.16), (-0.1, q * 0.45 + 0.085, 1.16), 0.012, 8)
            bx(S["plate"], -0.05, -0.02, -0.4, 0.4, 1.3, 1.5); bx(S["gold"], -0.055, -0.045, -0.42, 0.42, 1.28, 1.3); bx(S["gold"], -0.055, -0.045, -0.42, 0.42, 1.5, 1.52)
            cz(S["iron_s"], 0, 0, 1.86, 1.98, 0.03, 0.03, 12); cz(S["gold_s"], 0, 0, 1.955, 1.99, 0.07, 0.07, 16)
    # the 13 stands of the scored rules: a foot, a post, a slanted name board in a brass frame, a stalk for its lamp
    for (sid, a) in UX_STANDS:
        with xf(None, RZd(a) @ T3(UXH["STAND_R"], 0, 0)):
            cz(S["iron_s"], 0, 0, 0, 0.035, 0.11, 0.09, 24); cz(S["brass_s"], 0, 0, 0.035, 0.5, 0.022, 0.018, 12); cz(S["gold_s"], 0, 0, 0.48, 0.52, 0.035, 0.03, 12)
            with xf(None, T3(-0.03, 0, 0.6) @ RYd(-32)):
                bx(S["plate"], -0.012, 0.012, -0.16, 0.16, -0.11, 0.11); bx(S["brass"], -0.018, -0.0125, -0.175, 0.175, -0.125, 0.125)
            cz(S["iron_s"], 0.05, 0, 0.5, 0.86, 0.008, 0.008, 8)
    # the dais in the middle; the rules board behind the leader (its tiles are "uxhall:tile", "uxhall:tile:s"); his desk post
    cz(S["stone_s"], 0, 0, 0, 0.06, 0.8, 0.8, 96); cz(S["stone_s"], 0, 0, 0.06, 0.12, 0.64, 0.64, 96); cz(S["gold_s"], 0, 0, 0.12, 0.128, 0.66, 0.6, 96)
    bx(S["plate"], -0.62, 0.62, 0.56, 0.6, 0.22, 0.84); bx(S["gold"], -0.65, 0.65, 0.55, 0.61, 0.84, 0.87); bx(S["gold"], -0.65, 0.65, 0.55, 0.61, 0.19, 0.22)
    for q in (-1, 1): cz(S["brass_s"], q * 0.64, 0.58, 0.12, 0.9, 0.022, 0.022, 12); orb(S["gold_s"], q * 0.64, 0.58, 0.94, 0.04, 1, 14)
    cz(S["holo_s"], 0.42, -0.1, 0.128, 0.6, 0.1, 0.07, 24); cz(S["brass_s"], 0.42, -0.1, 0.6, 0.63, 0.13, 0.13, 24)
    # the waiting mats by the door, for apps not measured yet
    for q in (-1, 1): bx(S["mat"], min(q * 0.4, q * 1.75), max(q * 0.4, q * 1.75), -2.02, -1.46, 0.016, 0.026); bx(S["gold"], min(q * 0.4, q * 1.75), max(q * 0.4, q * 1.75), -1.46, -1.44, 0.026, 0.034)

def ux_wall(S):
    """One 36 degree piece of the wall, whole, round angle 0: plinth, cornice with a gold line, a lit lancet window in a
    gold frame, a wall shaft with a gold cap at its right end (the next piece brings the other)."""
    R, WH = UXH["R"], UXH["WH"]
    arc_run(S["stone"], R, R + 0.22, -18, 18, 0, WH); arc_run(S["trim"], R - 0.03, R + 0.25, -18, 18, 0, 0.1)
    arc_run(S["trim"], R - 0.05, R + 0.27, -18, 18, WH, WH + 0.08); arc_run(S["gold"], R - 0.07, R + 0.29, -18, 18, WH + 0.08, WH + 0.11)
    bx(S["win"], R - 0.02, R + 0.01, -0.13, 0.13, 0.95, 1.6)
    madd(S["win"], [(R - 0.02, -0.13, 1.6), (R - 0.02, 0.13, 1.6), (R - 0.02, 0, 1.84), (R + 0.01, -0.13, 1.6), (R + 0.01, 0.13, 1.6), (R + 0.01, 0, 1.84)], [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)])
    for q in (-1, 1): tube(S["gold_s"], (R - 0.03, q * 0.15, 0.93), (R - 0.03, q * 0.15, 1.6), 0.012, 8); tube(S["gold_s"], (R - 0.03, q * 0.15, 1.6), (R - 0.03, 0, 1.87), 0.012, 8)
    bx(S["trim"], R - 0.06, R, -0.17, 0.17, 0.89, 0.93)
    # the outer face: a blind lancet and a buttress, so the hall reads as the tower's family from outside
    bx(S["trim"], R + 0.22, R + 0.25, -0.2, 0.2, 0.85, 0.9); bx(S["win"], R + 0.215, R + 0.235, -0.13, 0.13, 0.95, 1.6)
    with xf(None, RZd(-18)):
        cz(S["stone_s"], R - 0.02, 0, 0.1, WH, 0.07, 0.06, 16); cz(S["gold_s"], R - 0.02, 0, WH - 0.1, WH, 0.08, 0.1, 16); cz(S["trim_s"], R - 0.02, 0, 0.1, 0.22, 0.1, 0.08, 16)
        bx(S["stone"], R + 0.2, R + 0.4, -0.08, 0.08, -0.1, WH - 0.35); bx(S["trim"], R + 0.18, R + 0.42, -0.095, 0.095, WH - 0.35, WH - 0.29)
        cz(S["gold_s"], R + 0.3, 0, WH - 0.29, WH + 0.2, 0.075, 0.0, 8)

def ux_low(S):
    """The same piece, low (the near side): the plinth and a gold line."""
    R, LOW = UXH["R"], UXH["LOW"]
    arc_run(S["stone"], R, R + 0.22, -18, 18, 0, LOW); arc_run(S["trim"], R - 0.03, R + 0.25, -18, 18, 0, 0.1); arc_run(S["gold"], R - 0.02, R + 0.24, -18, 18, LOW, LOW + 0.02)

def ux_lamp(S):
    """A gate's signal lamp on its arch and the line of light on its threshold (gate space: the gate's middle, x outward)."""
    orb(S["white_s"], 0, 0, 2.06, 0.1, 1, 24); bx(S["whitef"], -0.12, 0.12, -0.34, 0.34, 0.07, 0.082)
def ux_slamp(S):
    """A stand's small lamp on its stalk (stand space)."""
    orb(S["white_s"], 0.05, 0, 0.9, 0.045, 1, 16)
def ux_tile(S):
    bx(S["whitef"], -0.54, -0.32, 0.545, 0.56, 0.56, 0.8)
def ux_tile_s(S):
    bx(S["whitef"], -0.57, -0.51, 0.545, 0.56, 0.27, 0.51)

def ux_info():
    R = UXH["R"]; lamps = [[(R - 0.35) * math.cos(math.radians(a)), (R - 0.35) * math.sin(math.radians(a)), 0.8, 2.2, 1.0, 0.69, 0.38, 0.7] for a in (18, 54, 90, 126, 162)]
    lamps += [[0, -0.3, 1.7, 3.6, 1.0, 0.89, 0.72, 0.9], [-1.9, -1.2, 1.4, 3.0, 1.0, 0.89, 0.72, 0.7], [1.9, -1.2, 1.4, 3.0, 1.0, 0.89, 0.72, 0.7]]
    return {"r": R, "out": UXH["OUT"], "wh": UXH["WH"], "low": UXH["LOW"], "pk": UXH["PK"], "door": UXH["DOOR"], "sect": UXH["SECT"], "drum": UXH["DRUM"], "gate_r": UXH["GATE_R"], "stand_r": UXH["STAND_R"],
            "gates": [[w, a] for w, a in UX_WALLS], "stands": [[s, round(a, 2)] for s, a in UX_STANDS], "leader": [0.0, 0.1, 0.128, -math.pi / 2], "tile": [0.28, 0.088], "lamps": lamps}
