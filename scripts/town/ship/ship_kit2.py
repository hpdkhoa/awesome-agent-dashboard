# Mothership detail kit and three battleship designs (the owner, 2026-12-24: "the details on the flagship look plain,
# improve it and make more design for me to choose." / "All the parts and details, check the engine flames and
# animations too"). Every surface gets three levels: the big shape, then parts (arcades, armour plates, gun houses,
# buttresses, turrets), then small things (columns, dentils, pipes, masts, lights, pods). Turrets and the radar are
# their own meshes so the engine can turn them. Our own models in the look of the great gothic battleships; no named
# ship is copied part for part and no emblem of that universe is used. Exec'd after ship_kit.py.

def barxz(m, x0, z0, x1, z1, y0, y1, w):
    L = math.hypot(x1 - x0, z1 - z0)
    with xf(None, T3(x0, 0, z0) @ Matrix.Rotation(-math.atan2(z1 - z0, x1 - x0), 4, "Y")): bx(m, 0, L, y0, y1, -w / 2, w / 2)

def arcade(S, x0, x1, y, z0, h, s, bay=0.5, wall="stone"):
    """A gothic arcade on the wall at y (it looks to side s): per bay a dark niche, a lit lancet with a pointed head, two
    round columns, a gold hood; a plinth, a row of dentils and a gold cornice along the whole run."""
    n = max(1, round((x1 - x0) / bay)); dx = (x1 - x0) / n; o = lambda d: y + s * d
    bx(S["trim"], x0, x1, o(0), o(0.035), z0, z0 + 0.07 * h); bx(S["gold"], x0, x1, o(0), o(0.05), z0 + 0.9 * h, z0 + 0.96 * h)
    for k in range(n):
        xc = x0 + (k + 0.5) * dx; a, b = z0 + 0.14 * h, z0 + 0.62 * h; hw = 0.2 * dx
        bx(S["dark"], xc - 0.32 * dx, xc + 0.32 * dx, o(0), o(0.012), z0 + 0.1 * h, z0 + 0.8 * h)
        bx(S["win"], xc - hw, xc + hw, o(0.012), o(0.02), a, b)
        madd(S["win"], [(xc - hw, o(0.012), b), (xc + hw, o(0.012), b), (xc, o(0.012), b + 1.5 * hw), (xc - hw, o(0.02), b), (xc + hw, o(0.02), b), (xc, o(0.02), b + 1.5 * hw)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
        barxz(S["gold"], xc - 0.3 * dx, b, xc, b + 1.8 * hw + 0.03, min(o(0.012), o(0.035)), max(o(0.012), o(0.035)), 0.022)
        barxz(S["gold"], xc, b + 1.8 * hw + 0.03, xc + 0.3 * dx, b, min(o(0.012), o(0.035)), max(o(0.012), o(0.035)), 0.022)
        for q in (-1, 1): cz(S["stone_s"], xc + q * 0.38 * dx, o(0.03), z0 + 0.07 * h, z0 + 0.8 * h, 0.035 * dx + 0.008, 0.03 * dx + 0.008, 8)
        for q in (-0.25, 0.25): bx(S["trim"], xc + q * dx - 0.05 * dx, xc + q * dx + 0.05 * dx, o(0), o(0.04), z0 + 0.82 * h, z0 + 0.9 * h)
def arcade_end(S, x, y0, y1, z0, h, s, bay=0.5):
    """The same arcade on an end wall at x (it looks to +x for s = 1)."""
    with xf(None, T3(x, 0, 0) @ RZd(90)): arcade(S, y0, y1, 0.0, z0, h, -s, bay)
def crenel(S, x0, x1, y0, y1, z, step=0.34, hh=0.11, key="stone"):
    """Battlements round the top edge of a tier."""
    n = max(2, round((x1 - x0) / step))
    for k in range(n):
        if k % 2: continue
        xa = x0 + k * (x1 - x0) / n; xb = xa + (x1 - x0) / n
        for (ya, yb) in ((y0, y0 + 0.08), (y1 - 0.08, y1)): bx(S[key], xa, xb, ya, yb, z, z + hh)
    m = max(2, round((y1 - y0) / step))
    for k in range(m):
        if k % 2: continue
        ya = y0 + k * (y1 - y0) / m; yb = ya + (y1 - y0) / m
        for (xa, xb) in ((x0, x0 + 0.08), (x1 - 0.08, x1)): bx(S[key], xa, xb, ya, yb, z, z + hh)
def tier(S, x0, x1, hw, z0, z1, bay=0.5, ends=True, towers=0.0, fins=True, sink=0.0):
    """One storey of a superstructure: the block, arcades on both flanks (and both ends), battlements, buttress fins
    with pinnacles, a small eight sided tower on each corner (towers = its half width, 0 = none)."""
    # sink: the block's under side goes this far below z0, into what it stands on. A citadel foot that lay in the deck's own
    # plane (z 1.00) flickered in black and white stripes when the hall view cut the ship open (the owner, 2026-12-25:
    # "got disrupted display and it is emptied with white stripe like the broken old TV").
    bx(S["stone"], x0, x1, -hw, hw, z0 - sink, z1)
    for s in (-1, 1): arcade(S, x0 + 0.12, x1 - 0.12, s * hw, z0, z1 - z0, s, bay)
    if ends:
        for (xe, s) in ((x1, 1), (x0, -1)): arcade_end(S, xe, -hw + 0.12, hw - 0.12, z0, z1 - z0, s, bay)
    crenel(S, x0, x1, -hw, hw, z1)
    if fins:
        n = max(1, round((x1 - x0) / (bay * 4)))
        for k in range(n + 1):
            xq = x0 + k * (x1 - x0) / n
            for s in (-1, 1): bx(S["trim"], xq - 0.06, xq + 0.06, s * hw, s * (hw + 0.16), z0, z1 + 0.04); cz(S["gold_s"], xq, s * (hw + 0.08), z1 + 0.04, z1 + 0.42, 0.065, 0.0, 8)
    if towers:
        for sx in (x0, x1):
            for s in (-1, 1): spire2(S, sx, s * hw, z0, towers, (z1 - z0) + 0.5, towers * 4.2)

def spire2(S, x, y, z0, w, hb, hs, d=1, wall="stone_s", roof="roof_s"):
    """An eight sided tower: a shaft with eight lit lancets in two rows, a gold gallery with eight pinnacles, a steep roof
    with four dormers and a gold band, a ball and a spike. d = -1 hangs under the hull."""
    z1 = z0 + d * hb; zs = lambda q: z0 + d * hb * q
    cz(S[wall], x, y, z0, z1, 1.1 * w, 1.0 * w, 8); cz(S["trim"], x, y, z0, zs(0.07), 1.22 * w, 1.22 * w, 8)
    for k in range(8):
        with xf(None, T3(x, y, 0) @ RZd(k * 45)):
            for (qa, qb) in ((0.14, 0.44), (0.54, 0.86)): bx(S["win"], 0.96 * w, 1.0 * w + 0.012, -0.15 * w, 0.15 * w, zs(qa), zs(qb))
            bx(S["trim"], 0.98 * w, 1.06 * w, 0.36 * w, 0.46 * w, z0, z1)
            cz(S["gold_s"], 1.2 * w, 0, z1, z1 + d * 0.3 * hs, 0.09 * w + 0.006, 0.0, 6)
    cz(S["gold_s"], x, y, z1, z1 + d * 0.05 * hb, 1.32 * w, 1.32 * w, 8); r0 = 1.06 * w; zr = z1 + d * 0.05 * hb
    cz(S[roof], x, y, zr, zr + d * hs, r0, 0.0, 8); cz(S["gold_s"], x, y, zr + d * 0.5 * hs, zr + d * 0.54 * hs, 0.54 * r0, 0.5 * r0, 8)
    for k in range(4):
        with xf(None, T3(x, y, 0) @ RZd(k * 90 + 22.5)):
            bx(S[roof], 0.5 * r0, 0.86 * r0, -0.14 * w, 0.14 * w, zr + d * 0.1 * hs, zr + d * 0.3 * hs); bx(S["win"], 0.86 * r0, 0.87 * r0 + 0.008, -0.08 * w, 0.08 * w, zr + d * 0.13 * hs, zr + d * 0.26 * hs)
    zt = zr + d * hs; orb(S["gold_s"], x, y, zt, 0.1 * w + 0.014, seg=12); cz(S["gold_s"], x, y, zt, zt + d * 0.32 * hs, 0.012 + 0.02 * w, 0.0, 6)

def nave2(S, x0, x1, hw, z0, h, hr, by):
    """The cathedral: the old nave (lancets, piers, flying buttresses, roof crest) plus a clerestory under the eaves, a
    side aisle with its own arcade and lean-to roof on each flank, dormers on the roof, a spire2 at each corner."""
    nave(S, x0, x1, hw, z0 + 0.5 * h, 0.5 * h + 0.0, hr, 0.62, by=by)
    bx(S["stone"], x0, x1, -hw, hw, z0, z0 + 0.5 * h)
    for s in (-1, 1):
        ya, yb = s * hw, s * (by - 0.1)
        bx(S["stone"], x0, x1, min(ya, yb), max(ya, yb), z0, z0 + 0.42 * h); arcade(S, x0 + 0.1, x1 - 0.1, yb, z0, 0.42 * h, s, 0.44)
        madd(S["roof"], [(x0, ya, z0 + 0.6 * h), (x1, ya, z0 + 0.6 * h), (x1, yb, z0 + 0.42 * h), (x0, yb, z0 + 0.42 * h), (x0, ya, z0 + 0.42 * h), (x1, ya, z0 + 0.42 * h)], [(0, 1, 2, 3), (0, 3, 4), (1, 5, 2), (4, 3, 2, 5), (0, 4, 5, 1)])
        n = max(2, round((x1 - x0) / 1.3))
        for k in range(n):
            xc = x0 + (k + 0.5) * (x1 - x0) / n; zc = z0 + h + 0.3 * hr
            bx(S["roof"], xc - 0.13, xc + 0.13, s * hw * 0.3, s * hw * 0.74, zc, zc + 0.24); bx(S["win"], xc - 0.07, xc + 0.07, s * hw * 0.74, s * (hw * 0.74 + 0.012), zc + 0.03, zc + 0.2)
    for xe in (x0, x1):
        for s in (-1, 1): spire2(S, xe, s * hw, z0 + h, 0.14, 0.5, 0.75)

def hull_detail(S, X, wf, ztf, zbf, N, guns, belt0=-0.7):
    """The flanks: gold rails, ribs, armour plates in two tones, two stepped gun decks with gun houses, shields and lit
    ports, brackets under them, a lit bay line, two brass pipes and frames low on the hull, lifeboat pods, nav lights."""
    g0, g1 = guns
    for k in range(N):
        t = (k + 0.5) / N; x0, x1 = X(k / N), X((k + 1) / N); w = min(wf(k / N), wf((k + 1) / N)); zt = ztf(t); xc = (x0 + x1) / 2; zb = zbf(t)
        for s in (-1, 1):
            bx(S["gold"], x0, x1, s * (w - 0.03), s * (w + 0.05), zt - 0.47, zt - 0.4); bx(S["gold"], x0, x1, s * (w - 0.03), s * (w + 0.04), belt0 - 0.06, belt0 + 0.01)
            if k % 3 == 0: bx(S["hull2"], x0, x0 + 0.1, s * (w - 0.04), s * (w + 0.08), belt0 - 0.08, zt - 0.38)
            if g0 < t < g1:
                bx(S["hull2"], x0, x1, s * (w - 0.05), s * (w + 0.55), -0.62, 0.02); bx(S["gold"], x0, x1, s * (w + 0.5), s * (w + 0.6), -0.02, 0.05)
                bx(S["hull3"], x0, x1, s * (w - 0.05), s * (w + 0.3), 0.05, 0.5); bx(S["gold"], x0, x1, s * (w + 0.25), s * (w + 0.35), 0.48, 0.54)
                if k % 4 == 1:                                     # a gun house on the lower deck: a shield, two barrels with muzzle rings
                    bx(S["hull3"], xc - 0.3, xc + 0.3, s * (w + 0.5), s * (w + 0.72), -0.52, -0.08); bx(S["gold"], xc - 0.32, xc + 0.32, s * (w + 0.5), s * (w + 0.74), -0.1, -0.06)
                    for dxg in (-0.11, 0.11): cy(S["iron_s"], xc + dxg, s * (w + 0.7), s * (w + 1.3), -0.3, 0.06, 0.05, 10); cy(S["gold_s"], xc + dxg, s * (w + 1.24), s * (w + 1.32), -0.3, 0.075, 0.075, 10)
                if k % 4 == 3:                                     # a lighter gun on the upper deck, a bracket under the lower deck
                    cy(S["iron_s"], xc, s * (w + 0.28), s * (w + 0.78), 0.27, 0.045, 0.04, 10); bx(S["dark"], xc - 0.12, xc + 0.12, s * (w + 0.28), s * (w + 0.33), 0.17, 0.37)
                    skew(S["trim"], xc, 0.04, s * (w - 0.02), -1.0, s * (w + 0.5), -0.64, 0.07)
                if k % 2 == 0: bx(S["win"], xc - 0.05, xc + 0.05, s * (w + 0.55), s * (w + 0.562), -0.6, -0.52); bx(S["win"], xc - 0.05, xc + 0.05, s * (w + 0.3), s * (w + 0.312), 0.07, 0.13)
            elif 0.04 < t < 0.86:
                if (k // 3) % 2 == 0: bx(S["hull3"], x0 + 0.02, x1 - 0.01, s * (w - 0.02), s * (w + 0.035), belt0 + 0.06, zt - 0.52)
                if k % 3 == 1:
                    for zg in (-0.42, -0.14, 0.14): bx(S["dark"], xc - 0.09, xc + 0.09, s * (w - 0.02), s * (w + 0.045), zg - 0.07, zg + 0.07); cy(S["iron_s"], xc, s * w, s * (w + 0.32), zg, 0.035, 0.03, 8)
                if k % 3 == 2: bx(S["win"], xc - 0.06, xc + 0.06, s * (w + 0.03), s * (w + 0.045), zt - 0.66, zt - 0.58)
            if 0.1 < t < 0.72:
                wl = 0.82 * w; zl = zb + 0.62 * (belt0 - zb)
                bx(S["glow"], x0 + 0.05, x1 - 0.05, s * (wl + 0.1), s * (wl + 0.16), zl + 0.3, zl + 0.38)
                cx(S["brass_s"], x0, x1 + 0.01, s * (wl + 0.12), zl + 0.05, 0.07, 0.07, 8); cx(S["brass_s"], x0, x1 + 0.01, s * (wl + 0.02), zl - 0.16, 0.05, 0.05, 8)
                if k % 6 == 0: bx(S["hull2"], x0, x0 + 0.14, s * (wl - 0.1), s * (wl + 0.22), zl - 0.3, zl + 0.5)
                if k % 8 == 4: cx(S["hull3"], xc - 0.3, xc + 0.3, s * (w + 0.12), belt0 - 0.3, 0.13, 0.13, 10); orb(S["hull3"], xc + 0.3, s * (w + 0.12), belt0 - 0.3, 0.13, 1.0, 10); orb(S["hull3"], xc - 0.3, s * (w + 0.12), belt0 - 0.3, 0.13, 1.0, 10)

def turret_proto(T, n=2):
    """A great turret at the origin, firing to +x, unit size: barbette, sloped house, gold trims, range finder ears, a
    hatch, n barrels with breech blocks and three muzzle rings."""
    cz(T["iron_s"], 0, 0, 0, 0.26, 0.78, 0.72, 24); cz(T["gold_s"], 0, 0, 0.24, 0.3, 0.76, 0.76, 24)
    hloft(T["hull3"], [(x, [(-hw, 0.28), (hw, 0.28), (hw * 0.82, zt), (-hw * 0.82, zt)]) for (x, hw, zt) in ((-0.7, 0.5, 0.62), (0.1, 0.62, 0.78), (0.62, 0.5, 0.58))])
    bx(T["gold"], -0.72, 0.64, -0.03, 0.03, 0.6, 0.82); bx(T["gold"], -0.74, -0.66, -0.52, 0.52, 0.28, 0.66)
    for s in (-1, 1): bx(T["hull2"], -0.1, 0.2, s * 0.6, s * 0.84, 0.44, 0.6); cy(T["win"], 0.05, s * 0.84, s * 0.86, 0.52, 0.05, 0.05, 10)
    cz(T["iron_s"], -0.3, 0, 0.7, 0.8, 0.16, 0.16, 12); cz(T["iron_s"], -0.45, 0.3, 0.66, 1.25, 0.012, 0.008, 6)
    for k in range(n):
        yy = (k - (n - 1) / 2) * 0.42
        bx(T["dark"], 0.5, 0.72, yy - 0.14, yy + 0.14, 0.34, 0.6); cx(T["iron_s"], 0.6, 2.3, yy, 0.47, 0.1, 0.075, 12)
        for q in (1.2, 1.75, 2.22): cx(T["gold_s"], q, q + 0.09, yy, 0.47, 0.115, 0.115, 12)
def radar_proto(R):
    """A dish on a short pivot at the origin: it turns round z."""
    cz(R["iron_s"], 0, 0, 0, 0.3, 0.06, 0.05, 8)
    with xf(None, T3(0.1, 0, 0.42) @ Matrix.Rotation(math.radians(-70), 4, "Y")): orb(R["gold_s"], 0, 0, 0, 0.5, 0.3, 20); cz(R["iron_s"], 0, 0, 0, 0.34, 0.02, 0.01, 6); orb(R["win"], 0, 0, 0.36, 0.045, 1.0, 8)
    bx(R["iron"], -0.5, 0.5, -0.02, 0.02, 0.26, 0.3)

def engines2(S, x, spots):
    """Engine bells that stand well out of the block: a mount ring, a ribbed bell, a gold lip with petals, a lit throat."""
    for (y, z, r) in spots:
        cx(S["iron_s"], x + 0.5 * r, x - 0.3 * r, y, z, 0.86 * r, 0.86 * r, 32); cx(S["gold_s"], x - 0.3 * r, x - 0.42 * r, y, z, 0.92 * r, 0.92 * r, 32)
        cx(S["eng_s"], x - 0.42 * r, x - 2.3 * r, y, z, 0.62 * r, r, 40); cx(S["gold_s"], x - 2.3 * r, x - 2.44 * r, y, z, 1.06 * r, 1.06 * r, 40)
        cx(S["glow_s"], x - 1.2 * r, x - 1.3 * r, y, z, 0.7 * r, 0.66 * r, 32); cx(S["dark"], x - 2.3 * r, x - 2.36 * r, y, z, 0.96 * r, 0.9 * r, 32)
        for k in range(12):
            with xf(None, T3(0, y, z) @ Matrix.Rotation(k * math.pi / 6, 4, "X")):
                bx(S["trim"], x - 2.2 * r, x - 0.5 * r, -0.035 * r, 0.035 * r, 0.7 * r, 1.04 * r); bx(S["gold"], x - 2.62 * r, x - 2.4 * r, -0.12 * r, 0.12 * r, 0.98 * r, 1.08 * r)
        for q in (0.95, 1.6): cx(S["gold_s"], x - q * r, x - (q + 0.07) * r, y, z, (0.62 + 0.2 * q) * r + 0.02, (0.62 + 0.2 * q) * r + 0.02, 40)

SCHEME = {"F": dict(hull="#22262f", hull2="#39404c", hull3="#4c5565", stone="#ddd3bf", trim="#8f8672", roof="#1f2f58", gold="#e0ae3c", banner="#9c1f1f", eng="#3a3d44"),
          "G": dict(hull="#1c2627", hull2="#2e3f40", hull3="#40585a", stone="#cdc2a6", trim="#7d745f", roof="#5e1d1d", gold="#c99a45", banner="#1f2f58", eng="#33373a"),
          "E": dict(hull="#d9cdb2", hull2="#bfb293", hull3="#ece3cd", stone="#f2ecdd", trim="#a99d82", roof="#27407a", gold="#e9b93c", banner="#9c1f1f", eng="#4a4d55")}
for _k in "PLK": SCHEME[_k] = SCHEME["G"]                         # v5: design B's colours on the three new prows
def materials2(kind, night, tag):
    e = 1.0 if night else 0.55; b = SCHEME[kind]; m = lambda n, c, r=0.6, me=0.0, em=None: mat("mk%s-%s" % (kind, n), c, r, me, em)
    mm = {"hull": m("hull", b["hull"], 0.5, 0.55), "hull2": m("hull2", b["hull2"], 0.45, 0.6), "hull3": m("hull3", b["hull3"], 0.4, 0.65), "stone": m("stone", b["stone"], 0.75), "trim": m("trim", b["trim"], 0.6, 0.2),
          "roof": m("roof", b["roof"], 0.4, 0.3), "gold": m("gold", b["gold"], 0.28, 0.9), "iron": m("iron", "#2a2c31", 0.4, 0.8), "brass": m("brass", "#c08a3a", 0.3, 0.85), "win": m("win", "#ffd27a", 0.3, 0, "#ffd27a"),
          "glow": m("glow", "#8fd8ff", 0.2, 0, "#8fd8ff"), "banner": m("banner", b["banner"], 0.8), "eng": m("eng", b["eng"], 0.35, 0.8), "dark": m("dark", "#15171b", 0.6, 0.3),
          "red": m("red", "#ff4030", 0.3, 0, "#ff3020"), "green": m("green", "#30ff70", 0.3, 0, "#20ff60")}
    for k in ("win", "glow", "red", "green"): mm[k].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = (5.0 if k != "win" else 3.2) * e
    S = {k: Mesh("%s-%s" % (tag, k), v) for k, v in mm.items()}
    for k, src in (("gold_s", "gold"), ("roof_s", "roof"), ("glow_s", "glow"), ("iron_s", "iron"), ("stone_s", "stone"), ("hull_s", "hull2"), ("brass_s", "brass"), ("eng_s", "eng")): S[k] = Mesh("%s-%s" % (tag, k), mm[src])
    return S

PARAMS = {"F": dict(L=54.0, W=2.9, rise=3.4, drop=1.9, taper=(0.6, 0.86), guns=(0.16, 0.74), prow="wedge", citadel="ziggurat", wings=None, noz="ring7", vanes=4),
          "G": dict(L=62.0, W=3.3, rise=4.4, drop=2.4, taper=(0.56, 0.84), guns=(0.14, 0.72), prow="crown", citadel="twin", wings="battery", noz="big3", vanes=4),
          "E": dict(L=56.0, W=3.5, rise=2.6, drop=1.6, taper=(0.62, 0.88), guns=(0.18, 0.7), prow="sun", citadel="basilica", wings="swept", noz="line5", vanes=2)}

# v5 (the owner, 2026-12-24: "B. Twin tower dreadnought", "change the dome to option C and I need the ramp to change so the
# front of the ship look better with the space ship"): design B with design C's dome between its towers, and three
# fronts with no sea ship's upswept bow: P a tall armoured plough with a ram, L a great lance gun, K a twin fork.
for _k, _bow, _nose in (("P", "plough", 5.6), ("L", "lance", 10.9), ("K", "fork", 11.6)): PARAMS[_k] = dict(PARAMS["G"], prow=_bow, bow=_bow, dome="basilica", nose=_nose)

# v6 (the owner, 2026-12-24: "B. Lance", "shorten the lance and integrate it directly into the body, then the decoration of
# the lance need to have more, make its design to be the signature of this flag ship"; "cut down the tower"): the lance
# is built into the bow (a vaulted nave over the gun, a rose muzzle in a great round bow plate, four mandible blades).
# "cut down the tower" reads two ways, one kind each: T = the two towers one storey lower, no bridge; N = no great towers.
PARAMS["T"] = dict(PARAMS["G"], prow="lance2", bow="lance2", dome="basilica", nose=3.4, towers="low"); PARAMS["N"] = dict(PARAMS["T"], towers="none", stern="basilica")
for _k in "TN": SCHEME[_k] = SCHEME["G"]
# v7 (the owner, 2026-12-24: "cut the middle one so the ship shorter"): the stern towers stand whole again (3 storeys, the
# bridge, the dome between them). "the middle one ... shorter" reads two ways, one kind each: M = the great spire in the
# middle of the ship is gone (the ship is lower there); S = the middle section is cut out with it, one cathedral, not
# two, and the hull is 12 shorter (length 67.5 -> 55.5).
PARAMS["M"] = dict(PARAMS["G"], prow="lance2", bow="lance2", dome="basilica", nose=3.4, mid=False); PARAMS["S"] = dict(PARAMS["M"], L=50.0, nave="single")
for _k in "MS": SCHEME[_k] = SCHEME["G"]
# v8 (the owner, 2026-12-24: "I need more decoration on the ship, the shape is ok"): U = M with the decoration of adorn(), V = S with it.
PARAMS["U"] = dict(PARAMS["M"], deco=True); PARAMS["V"] = dict(PARAMS["S"], deco=True)
for _k in "UV": SCHEME[_k] = SCHEME["G"]

# v8 (the owner, 2026-12-24: "I need more decoration on the ship, the shape is ok"): the shape is not touched; the plain
# surfaces (the deck edge, the flanks, the belly, the wings, the engine block, the tower tops) get their own small things.
def statue(S, x, y, z, k=1.0, deg=0.0):
    """A gold winged figure with a spear on a plinth; it looks along +x before the turn."""
    with xf(S, T3(x, y, z) @ RZd(deg) @ Matrix.Scale(k, 4)):
        bx(S["trim"], -0.1, 0.1, -0.1, 0.1, 0, 0.14); bx(S["gold"], -0.12, 0.12, -0.12, 0.12, 0.14, 0.17)
        cz(S["gold_s"], 0, 0, 0.17, 0.52, 0.085, 0.04, 8); orb(S["gold_s"], 0, 0, 0.57, 0.05, 1.0, 8)
        for q in (-1, 1):
            madd(S["gold"], [(-0.02, q * 0.03, 0.46), (-0.07, q * 0.27, 0.76), (-0.02, q * 0.04, 0.27), (-0.04, q * 0.03, 0.46), (-0.09, q * 0.27, 0.76), (-0.04, q * 0.04, 0.27)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
        cz(S["gold_s"], 0.08, 0.0, 0.17, 0.8, 0.008, 0.008, 5); cz(S["gold_s"], 0.08, 0.0, 0.8, 0.9, 0.022, 0.0, 5)
def lantern(S, x, y, z, r=0.09, drop=0.4):
    """A lit lantern on a chain, hung under (x, y, z)."""
    zb = z - drop; cz(S["iron_s"], x, y, zb, z, 0.012, 0.012, 5); cz(S["gold_s"], x, y, zb - 0.05, zb, r * 1.15, r * 0.35, 6)
    orb(S["win"], x, y, zb - 0.05 - r, r, 1.15, 8); cz(S["gold_s"], x, y, zb - 0.05 - 2.1 * r - 0.12, zb - 0.05 - 2.0 * r, 0.0, r * 0.6, 6)
def pennon(S, x, y, z, wd, ht, key="banner"):
    """A cloth banner in the x-z plane at y, hung under z from a gold bar: a swallow tail, a gold sun with eight rays."""
    bx(S["gold"], x - wd / 2 - 0.05, x + wd / 2 + 0.05, y - 0.03, y + 0.03, z - 0.06, z); bx(S[key], x - wd / 2, x + wd / 2, y - 0.01, y + 0.01, z - ht, z - 0.06)
    for q in (-1, 1): madd(S[key], [(x, y - 0.01, z - ht), (x + q * wd / 2, y - 0.01, z - ht), (x + q * wd / 2, y - 0.01, z - ht - 0.45 * wd), (x, y + 0.01, z - ht), (x + q * wd / 2, y + 0.01, z - ht), (x + q * wd / 2, y + 0.01, z - ht - 0.45 * wd)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
    zc = z - 0.42 * ht; cy(S["gold_s"], x, y - 0.018, y + 0.018, zc, 0.2 * wd, 0.2 * wd, 16)
    for q in range(8):
        with xf(S, T3(x, y, zc) @ Matrix.Rotation(q * math.pi / 4, 4, "Y")): bx(S["gold"], -0.02 * wd / 0.5, 0.02 * wd / 0.5, -0.016, 0.016, 0.25 * wd, 0.38 * wd)
    bx(S["gold"], x - wd / 2, x + wd / 2, y - 0.014, y + 0.014, z - ht + 0.02, z - ht + 0.07)
def streamer(S, x, z, ln, ht, key="banner"):
    """A long pennant streaming aft (-x) from a mast top, waving; a thin two sided cloth."""
    n = 10; A = []; B = []
    for i in range(n + 1):
        u = i / n; xi = x - ln * u; yi = 0.22 * math.sin(u * 7.0) * u; zt = z + 0.08 * math.sin(u * 5.0); hb = ht * (1 - 0.85 * u)
        A += [(xi, yi - 0.012, zt), (xi, yi - 0.012, zt - hb)]; B += [(xi, yi + 0.012, zt), (xi, yi + 0.012, zt - hb)]
    f = []
    for i in range(n): a = 2 * i; f += [(a, a + 2, a + 3, a + 1)]
    m = 2 * (n + 1); f += [(m + q[0], m + q[3], m + q[2], m + q[1]) for q in f]
    for i in range(n): a = 2 * i; f += [(a, m + a, m + a + 2, a + 2), (a + 1, a + 3, m + a + 3, m + a + 1)]
    f += [(0, 1, m + 1, m), (2 * n, m + 2 * n, m + 2 * n + 1, 2 * n + 1)]
    madd(S[key], A + B, f); cz(S["gold_s"], x, 0, z - ht - 0.1, z + 0.12, 0.02, 0.02, 6); orb(S["gold_s"], x, 0, z + 0.14, 0.05, 1.0, 8)

def adorn(S, P, X, wf, ztf, zbf, info, h, e0):
    L, W = P["L"], P["W"]; N = int(L * 3); b0 = -0.7; g0, g1 = P["guns"]; cnt = {"statues": 0, "lanterns": 0, "banners": 0, "ribs": 0, "pipes": 0, "windows": 0}
    T = lambda x: (x + h) / L
    # ---- the deck edge: a battlement bulwark, a gold figure beside every side spire, strings of lit lamps between them ----
    sx0, sx1 = -h + 15.5, h - 10.5
    for k in range(int(0.26 * N), int(0.8 * N)):
        t = (k + 0.5) / N; w = wf(t); ye = 0.86 * w
        if ye < 2.05 or k % 2: continue
        for s in (-1, 1): bx(S["hull3"], X(k / N) + 0.03, X((k + 1) / N) - 0.03, s * (ye - 0.1), s * (ye - 0.02), ztf(t) - 0.01, ztf(t) + 0.13); bx(S["gold"], X(k / N) + 0.03, X((k + 1) / N) - 0.03, s * (ye - 0.11), s * (ye - 0.01), ztf(t) + 0.13, ztf(t) + 0.155)
    xs = [sx0 + 0.6 + k * 2.1 for k in range(int((sx1 - sx0) / 2.1))]; xs = [x for x in xs if 0.86 * wf(T(x)) - 0.3 >= 2.42]
    for i, x in enumerate(xs):
        for s in (-1, 1):
            ye = 0.86 * wf(T(x)) - 0.3; statue(S, x, s * ye, ztf(T(x)), 1.25, 90 * s); cnt["statues"] += 1
            if i + 1 < len(xs):
                x2 = xs[i + 1]; y2 = 0.86 * wf(T(x2)) - 0.3
                for q in range(1, 6):
                    u = q / 6.0; sag = 0.5 - 0.26 * math.sin(u * math.pi); xl = lerp(x, x2, u); yl = s * lerp(ye, y2, u); orb(S["win"], xl, yl, ztf(T(x)) + sag, 0.042, 1.0, 6); cnt["lanterns"] += 1
                    cz(S["iron_s"], xl, yl, ztf(T(x)), ztf(T(x)) + sag, 0.009, 0.009, 4) if q == 3 else None
    # ---- the gun decks: gold pointed tracery on the upper deck's face, a banner under every second gun house, a shield between ----
    for k in range(N):
        t = (k + 0.5) / N
        if not g0 < t < g1: continue
        x0, x1 = X(k / N), X((k + 1) / N); xc = (x0 + x1) / 2; w = min(wf(k / N), wf((k + 1) / N))
        for s in (-1, 1):
            if k % 4 != 3:
                ya, yb = sorted((s * (w + 0.3), s * (w + 0.325)))
                barxz(S["gold"], x0 + 0.03, 0.1, xc, 0.44, ya, yb, 0.026); barxz(S["gold"], xc, 0.44, x1 - 0.03, 0.1, ya, yb, 0.026)
            if k % 8 == 1: pennon(S, xc, s * (w + 0.62), -0.62, 0.56, 1.45, "banner" if (k // 8) % 2 else "roof"); cnt["banners"] += 1
            if k % 8 == 5: lantern(S, xc, s * (w + 0.62), -0.62, 0.085, 0.3); cnt["lanterns"] += 1
            if k % 4 == 2:                                         # a kite shield with a gold boss on the lower deck's face
                yy = s * (w + 0.55); yo = s * (w + 0.58)
                madd(S["banner"], [(xc - 0.13, yy, -0.14), (xc + 0.13, yy, -0.14), (xc + 0.13, yy, -0.32), (xc, yy, -0.5), (xc - 0.13, yy, -0.32), (xc - 0.13, yo, -0.14), (xc + 0.13, yo, -0.14), (xc + 0.13, yo, -0.32), (xc, yo, -0.5), (xc - 0.13, yo, -0.32)],
                     [(0, 1, 2, 3, 4), (9, 8, 7, 6, 5), (0, 5, 6, 1), (1, 6, 7, 2), (2, 7, 8, 3), (3, 8, 9, 4), (4, 9, 5, 0)])
                cy(S["gold_s"], xc, yo, yo + s * 0.03, -0.27, 0.05, 0.02, 8)
    # ---- the belly: vault ribs from the belt down to the keel, a gold boss on each, two rows of small lit windows, a lantern
    # under every second rib ----
    ring = lambda t: (wf(t), zbf(t))
    for k in range(int(0.07 * N), int(0.9 * N)):
        t = (k + 0.5) / N; w, zb = ring(t); zc = zb + 0.62 * (b0 - zb); zl = zb + 0.10 * (b0 - zb); xc = X(t)
        if k % 6 == 3:
            for s in (-1, 1):
                skew(S["hull3"], xc, 0.07, s * (w + 0.03), b0 - 0.1, s * (0.82 * w + 0.03), zc - 0.1, 0.12); skew(S["hull3"], xc, 0.07, s * (0.82 * w + 0.02), zc - 0.1, s * 0.30 * w, zl - 0.09, 0.12)
                skew(S["gold"], xc, 0.03, s * (w + 0.06), b0 - 0.13, s * (0.82 * w + 0.06), zc - 0.13, 0.05); orb(S["gold_s"], xc, s * (0.82 * w + 0.06), zc - 0.06, 0.12, 1.0, 10); cnt["ribs"] += 1
                if (k // 6) % 2 == 0 and 0.12 < t < 0.86: lantern(S, xc, s * (0.82 * w + 0.06), zc - 0.16, 0.1, 0.35); cnt["lanterns"] += 1
        elif (k * 7 + 3) % 5 != 0:
            for s in (-1, 1):
                for u in (0.2, 0.72):
                    if (k * 13 + int(u * 10) + (s > 0)) % 4 == 0: continue
                    yy = w * (1 - 0.18 * u); zz = b0 + (zc - b0) * u; bx(S["win"], xc - 0.05, xc + 0.05, s * (yy - 0.03), s * (yy + 0.012), zz - 0.035, zz + 0.035); cnt["windows"] += 1
    # ---- the battery wings: ribs with gold caps and pinnacles, lit strips, a gold leading edge, figures and battlements on the
    # tip house, three banners under each wing ----
    if P["wings"] == "battery":
        for s in (-1, 1):
            for i, u in enumerate((0.1, 0.27, 0.44, 0.61, 0.78)):
                d = lerp(W - 0.2, W + 4.6, u); xa = lerp(-6.5, -5.4, u); xb = lerp(3.5, -0.5, u); zt = lerp(0.9, 0.55, u); zb = lerp(-1.5, -0.5, u)
                bx(S["hull3"], xa - 0.05, xb - 0.45, s * d - 0.07, s * d + 0.07, zt - 0.03, zt + 0.09); bx(S["gold"], xa - 0.05, xb - 0.45, s * d - 0.03, s * d + 0.03, zt + 0.09, zt + 0.12)
                orb(S["gold_s"], xb - 0.45, s * d, zt + 0.06, 0.1, 1.0, 10); cz(S["gold_s"], xa + 0.1, s * d, zt + 0.09, zt + 0.6, 0.07, 0.0, 6)
                bx(S["hull3"], xa - 0.05, xb - 0.45, s * d - 0.07, s * d + 0.07, zb - 0.09, zb + 0.03)
                if i < 4: dm = d + 0.41; bx(S["glow"], xa + 1.2, xa + 3.0, s * dm - 0.05, s * dm + 0.05, lerp(0.9, 0.55, u + 0.085) - 0.01, lerp(0.9, 0.55, u + 0.085) + 0.012)
                if i in (1, 2, 3): pennon(S, lerp(xa, xb, 0.45), s * d, zb - 0.09, 0.8, 2.1, "roof" if i % 2 else "banner"); cnt["banners"] += 1
            secs = []
            for i in range(9):
                u = i / 8; d = lerp(W - 0.2, W + 4.6, u); xb = lerp(3.5, -0.5, u); zm = (lerp(0.9, 0.55, u) + lerp(-1.5, -0.5, u)) / 2
                ring4 = [(xb - 0.08, zm - 0.1), (xb + 0.07, zm - 0.1), (xb + 0.07, zm + 0.1), (xb - 0.08, zm + 0.1)]; secs.append((d, [(-px if s > 0 else px, pz) for (px, pz) in (ring4 if s > 0 else ring4[::-1])]))
            with xf(S, RZd(90 * s)): hloft(S["gold"], secs)
            ty = s * (W + 4.9); crenel(S, -6.2, -0.2, ty - 0.7, ty + 0.7, 0.97, 0.3, 0.09, "hull3")
            for xq in (-6.0, -3.2, -0.4): statue(S, xq, ty + s * 0.55, 0.97, 1.2, 90 * s); cnt["statues"] += 1
            pennon(S, -3.2, ty + s * 0.74, -0.9, 1.3, 2.8, "banner"); cnt["banners"] += 1
            for xq in (-5.6, -0.8): lantern(S, xq, ty, -0.87, 0.13, 0.5); cnt["lanterns"] += 1
    # ---- the engine block: two banks of organ pipes on its roof, a great stern lantern on each quarter ----
    for s in (-1, 1):
        bx(S["gold"], e0 + 0.55, e0 + 2.0, s * 0.3, s * 3.2, 1.78, 1.9)
        for row, xr in enumerate((e0 + 0.95, e0 + 1.6)):
            for j in range(9):
                yy = s * (0.5 + j * 0.3 + 0.15 * row); hp = (2.5 - 0.22 * j) * (1.0 if row == 0 else 0.7); r = 0.115 - 0.004 * j
                cz(S["brass_s"], xr, yy, 1.9, 1.9 + hp, r, r, 10); cz(S["gold_s"], xr, yy, 1.9 + hp - 0.06, 1.9 + hp, r + 0.02, r + 0.02, 10); cz(S["dark"], xr, yy, 1.9 + hp, 1.9 + hp + 0.004, r - 0.02, r - 0.02, 10)
                bx(S["dark"], xr - 0.01 - r, xr - r + 0.01, yy - 0.045, yy + 0.045, 2.1, 2.3); cnt["pipes"] += 1
        bx(S["gold"], e0 + 0.55, e0 + 2.0, s * 0.3, s * 3.2, 2.45, 2.5) if False else None
        xl, yl, zl = e0 - 0.35, s * 3.3, 2.1
        bx(S["iron"], xl - 0.06, e0 + 0.3, yl - 0.05, yl + 0.05, 1.72, 1.82); cz(S["gold_s"], xl, yl, 1.82, 1.95, 0.12, 0.3, 8); cz(S["win"], xl, yl, 1.95, 2.55, 0.26, 0.26, 8)
        for q in range(8):
            with xf(S, T3(xl, yl, 0) @ RZd(q * 45)): bx(S["gold"], 0.25, 0.3, -0.025, 0.025, 1.95, 2.55)
        cz(S["gold_s"], xl, yl, 2.55, 2.63, 0.34, 0.34, 8); cz(S["roof_s"], xl, yl, 2.63, 3.15, 0.3, 0.0, 8); orb(S["gold_s"], xl, yl, 3.17, 0.06, 1.0, 8); cnt["lanterns"] += 1
    # ---- the two great towers: a long pennant streams aft from each spire ----
    if P.get("stern", P["citadel"]) == "twin" and P.get("towers") != "low":
        c0, c1 = -h + 3.6, -h + 15.0
        for i, xt in enumerate((c0 + 2.0, c1 - 2.0)): streamer(S, xt, 18.9, 3.6, 0.8, "banner" if i else "roof"); cnt["banners"] += 1
    # ---- the nave roofs: a row of gold finials along each ridge ----
    info["deco"] = cnt

def basilica_dome(S, x, z0, k, spire=(0.8, 2.4)):
    """Design C's dome, stood at (x, 0, z0) at scale k: a drum with 24 columns and lit windows between two gold rings,
    a gold dome with 16 ribs, a lantern and an eight sided spire."""
    with xf(S, T3(x, 0, z0) @ Matrix.Scale(k, 4)):
        cz(S["stone_s"], 0, 0, 0, 2.0, 2.1, 2.1, 48); cz(S["gold_s"], 0, 0, 1.96, 2.12, 2.2, 2.2, 48); cz(S["gold_s"], 0, 0, 0, 0.12, 2.2, 2.2, 48)
        for q in range(24):
            with xf(S, RZd(q * 15)): cz(S["stone_s"], 2.14, 0, 0.12, 1.96, 0.09, 0.08, 8); bx(S["win"], 2.08, 2.11, 0.14, 0.42, 0.4, 1.7)
        orb(S["gold_s"], 0, 0, 2.1, 2.05, 1.0, 48)
        for q in range(16):
            with xf(S, T3(0, 0, 2.1) @ RZd(q * 22.5)): barxz(S["trim"], 2.06, 0, 0.3, 2.04, -0.03, 0.03, 0.05)
        cz(S["stone_s"], 0, 0, 4.1, 4.7, 0.4, 0.4, 16); spire2(S, 0, 0, 4.7, 0.3, spire[0], spire[1])

def warship(S, P):
    L, W = P["L"], P["W"]; X = lambda t: -L / 2 + t * L; ta, tb = P["taper"]; info = {"turrets": [], "radars": [], "lights": []}
    wf = lambda t: W * (lerp(0.92, 1.0, sstep(0, 0.12, t)) * lerp(1.0, 0.56, sstep(ta, tb, t)) * lerp(1.0, 0.1, sstep(tb, 1.0, t)))
    ztf = lambda t: 1.0 + P["rise"] * sstep(0.82, 1.0, t); zbf = lambda t: lerp(-2.0, -2.5, sstep(0, 0.2, t)) - P["drop"] * sstep(0.7, 0.9, t) + (P["drop"] + 1.5) * sstep(0.9, 1.0, t) ** 1.5
    bow = P.get("bow"); base_w = lambda t, end: W * (lerp(0.92, 1.0, sstep(0, 0.12, t)) * lerp(1.0, 0.56, sstep(ta, tb, t)) * lerp(1.0, end, sstep(tb, 1.0, t)))
    if bow == "plough": wf = lambda t: base_w(t, 0.07); ztf = lambda t: 1.0 + 1.7 * sstep(0.86, 1.0, t); zbf = lambda t: lerp(-2.0, -2.5, sstep(0, 0.2, t)) - 3.6 * sstep(0.74, 0.985, t)
    elif bow == "lance": wf = lambda t: base_w(t, 0.6); ztf = lambda t: 1.0; zbf = lambda t: lerp(-2.0, -2.5, sstep(0, 0.2, t)) + 0.7 * sstep(0.8, 1.0, t)
    elif bow == "lance2": wf = lambda t: base_w(t, 0.8); ztf = lambda t: 1.0 + 0.5 * sstep(0.8, 1.0, t); zbf = lambda t: lerp(-2.0, -2.5, sstep(0, 0.2, t)) + 0.5 * sstep(0.8, 1.0, t)
    elif bow == "fork": wf = lambda t: base_w(t, 0.85); ztf = lambda t: 1.0 + 0.2 * sstep(0.86, 1.0, t); zbf = lambda t: lerp(-2.0, -2.5, sstep(0, 0.2, t))
    N = int(L * 3); hloft(S["hull"], [(X(k / N), hull_ring(wf(k / N), ztf(k / N), zbf(k / N), -0.7, ztf(k / N) - 0.45)) for k in range(N + 1)])
    hull_detail(S, X, wf, ztf, zbf, N, P["guns"])
    h = L / 2
    # ---- the prow ----
    n = 48
    hloft(S["gold"], [(X(t), [(-0.9 * wf(t) - 0.04, ztf(t) - 0.03), (0.9 * wf(t) + 0.04, ztf(t) - 0.03), (0.9 * wf(t) + 0.04, ztf(t) + 0.1), (0, ztf(t) + 0.26), (-0.9 * wf(t) - 0.04, ztf(t) + 0.1)]) for t in [lerp(0.8, 1.0, i / n) for i in range(n + 1)]])
    hloft(S["gold"], [(X(t), [(-wf(t) * 0.33 - 0.05, zbf(t) - 0.06), (wf(t) * 0.33 + 0.05, zbf(t) - 0.06), (wf(t) * 0.36 + 0.05, zbf(t) + 0.2), (-wf(t) * 0.36 - 0.05, zbf(t) + 0.2)]) for t in [lerp(0.68, 1.0, i / n) for i in range(n + 1)]])
    bx(S["gold"], h - 0.15, h + 0.1, -0.34, 0.34, zbf(1.0) - 0.05, ztf(1.0) + 0.25)
    for i in range(12):                                            # armour scales up the cheeks, a row of studs on each
        t = 0.8 + i * 0.016
        for s in (-1, 1):
            w = wf(t); bx(S["hull3"], X(t), X(t) + 0.62, s * (w - 0.02), s * (w + 0.06), -0.3 + 0.06 * i, ztf(t) - 0.6); bx(S["gold"], X(t) + 0.56, X(t) + 0.64, s * (w - 0.02), s * (w + 0.08), -0.3 + 0.06 * i, ztf(t) - 0.6)
            for q in range(4):
                if -0.02 + q * 0.34 < ztf(t) - 0.5: bx(S["gold"], X(t) + 0.2, X(t) + 0.28, s * (w + 0.05), s * (w + 0.09), -0.1 + q * 0.34, -0.02 + q * 0.34)
    for s in (-1, 1):
        for (tt, zz) in (((0.935, 0.5), (0.955, 1.1), (0.972, 1.7)) if not bow else ((0.925, -1.3), (0.945, -0.6), (0.962, 0.1))): cy(S["dark"], X(tt), s * (wf(tt) - 0.02), s * (wf(tt) + 0.08), zz, 0.2, 0.2, 16); cy(S["glow_s"], X(tt), s * (wf(tt) + 0.08), s * (wf(tt) + 0.1), zz, 0.13, 0.13, 16); cy(S["gold_s"], X(tt), s * (wf(tt) + 0.06), s * (wf(tt) + 0.09), zz, 0.24, 0.2, 16)
        bx(S["iron"], h - 3.4, h - 2.9, s * (wf(0.94) + 0.02), s * (wf(0.94) + 0.2), -1.4, -1.0); cz(S["iron_s"], h - 3.15, s * (wf(0.94) + 0.14), -2.2, -1.4, 0.03, 0.03, 6); bx(S["iron"], h - 3.4, h - 2.9, s * (wf(0.94) + 0.06), s * (wf(0.94) + 0.22), -2.4, -2.2)
    if P["prow"] == "wedge":
        cx(S["gold_s"], h, h + 2.8, 0, 0.9, 0.44, 0.0, 16); cx(S["iron_s"], h - 0.4, h + 0.2, 0, 0.9, 0.58, 0.52, 16)
        for s in (-1, 1):
            xd = X(0.875); wd = wf(0.875)
            cy(S["gold_s"], xd, s * (wd - 0.05), s * (wd + 0.14), -0.5, 1.5, 1.5, 64); cy(S["dark"], xd, s * (wd + 0.14), s * (wd + 0.16), -0.5, 1.26, 1.26, 64); cy(S["gold_s"], xd, s * (wd + 0.16), s * (wd + 0.24), -0.5, 0.55, 0.32, 32)
            for k in range(24):
                with xf(S, T3(xd, s * (wd + 0.16), -0.5) @ Matrix.Rotation(k * math.pi / 12, 4, "Y")): bx(S["gold"], -0.025, 0.025, 0, s * 0.03, 0.55, 1.26 if k % 2 == 0 else 1.0)
        for i in range(5): spire2(S, X(0.86 + 0.03 * i), 0, ztf(0.86 + 0.03 * i) + 0.2, 0.13, 0.4, 0.7)
    elif P["prow"] == "crown":
        for s in (-1, 1): cx(S["gold_s"], h - 0.3, h + 3.4, s * 0.5, 0.2, 0.36, 0.0, 12); cx(S["iron_s"], h - 0.8, h - 0.2, s * 0.5, 0.2, 0.48, 0.44, 12)
        hloft(S["gold"], [(x, [(-0.07, zc), (0.07, zc), (0.02, zc + hh), (-0.02, zc + hh)]) for (x, zc, hh) in ((X(0.86), ztf(0.86), 0.3), (X(0.93), ztf(0.93), 2.6), (X(0.985), ztf(0.985), 3.4), (X(1.0) + 0.3, ztf(1.0), 1.2))])
        for i in range(7):
            t = 0.84 + 0.022 * i
            for s in (-1, 1): spire2(S, X(t), s * 0.8 * wf(t), ztf(t) + 0.1, 0.15, 0.5 + 0.1 * i, 0.8 + 0.12 * i)
        for s in (-1, 1):
            xd = X(0.88); wd = wf(0.88)
            for (rr, kk) in ((1.7, "gold_s"), (1.2, "dark"), (0.7, "gold_s")): cy(S[kk], xd, s * (wd - 0.05), s * (wd + 0.1 + 0.03 * (2 - rr)), -0.4, rr, rr, 8 if rr > 1 else 32)
    elif P["prow"] in ("plough", "lance", "fork", "lance2"):
        def crown_spires(n):
            for i in range(n):
                t = 0.84 + 0.022 * i
                for s in (-1, 1): spire2(S, X(t), s * 0.8 * wf(t), ztf(t) + 0.1, 0.15, 0.5 + 0.08 * i, 0.8 + 0.1 * i)
        def fin4(x0, x1, zc, r0, r1, key="gold", n=4, a0=45.0):   # n swept fins round the x axis at height zc
            for q in range(n):
                with xf(S, T3(0, 0, zc) @ Matrix.Rotation(math.radians(a0 + q * 360.0 / n), 4, "X")):
                    madd(S[key], [(x0, -0.05, r0), (x0, 0.05, r0), (x0, 0.05, r1), (x0, -0.05, r1), (x1, -0.02, r0 * 0.4), (x1, 0.02, r0 * 0.4)], [(0, 1, 2, 3), (0, 3, 5, 4)[::1], (1, 4, 5, 2)[::1], (3, 2, 5), (0, 4, 1)])
        for s in (-1, 1):                                          # a great octagon seal on each cheek
            xd = X(0.88); wd = wf(0.88); zd = -1.5 if bow == "plough" else -0.7
            for (rr, kk) in ((1.5, "gold_s"), (1.1, "dark"), (0.62, "gold_s")): cy(S[kk], xd, s * (wd - 0.05), s * (wd + 0.1 + 0.03 * (2 - rr)), zd, rr, rr, 8 if rr > 1 else 32)
            cy(S["glow_s"], xd, s * (wd + 0.1), s * (wd + 0.17), zd, 0.3, 0.26, 24)
        if P["prow"] == "plough":
            crown_spires(6); zs0, zs1 = zbf(1.0), ztf(1.0); zr = -1.9
            R0 = [(-0.55, zs0 + 0.3), (0.55, zs0 + 0.3), (0.55, zs1 + 0.45), (-0.55, zs1 + 0.45)]; R1 = [(-0.22, zs0 - 0.35), (0.22, zs0 - 0.35), (0.22, zs1 + 0.95), (-0.22, zs1 + 0.95)]
            hloft(S["hull3"], [(h - 1.7, R0), (h + 0.5, R1)]); hloft(S["gold"], [(h + 0.5, R1), (h + 1.4, [(-0.03, zs0 + 0.5), (0.03, zs0 + 0.5), (0.03, zs1 + 0.3), (-0.03, zs1 + 0.3)])])
            hloft(S["gold"], [(h - 1.76, [(-0.6, zs1 + 0.45), (0.6, zs1 + 0.45), (0.6, zs1 + 0.62), (-0.6, zs1 + 0.62)]), (h + 0.56, [(-0.27, zs1 + 0.95), (0.27, zs1 + 0.95), (0.27, zs1 + 1.12), (-0.27, zs1 + 1.12)])])
            hloft(S["gold"], [(h - 1.76, [(-0.6, zs0 + 0.13), (0.6, zs0 + 0.13), (0.6, zs0 + 0.3), (-0.6, zs0 + 0.3)]), (h + 0.56, [(-0.27, zs0 - 0.52), (0.27, zs0 - 0.52), (0.27, zs0 - 0.35), (-0.27, zs0 - 0.35)])])
            for i in range(9):                                     # armour slabs stepped down the stem, a gold lip and a lit slit on each
                z = lerp(zs0 + 0.5, zs1 - 0.2, i / 8.0); xo = 0.12 * abs(i - 4)
                bx(S["hull3"], h - 2.6 - xo, h - 0.5, -0.66, 0.66, z, z + 0.5); bx(S["gold"], h - 2.66 - xo, h - 0.45, -0.69, 0.69, z + 0.5, z + 0.58)
                for s in (-1, 1): bx(S["win"], h - 2.2 - xo, h - 1.5 - xo, s * 0.66, s * 0.675, z + 0.18, z + 0.3)
            cx(S["iron_s"], h - 2.2, h + 1.3, 0, zr, 1.05, 0.9, 32)
            for q in (h - 2.1, h - 0.4, h + 1.15): cx(S["gold_s"], q, q + 0.2, 0, zr, 1.1 - 0.04 * (q - h + 2.1), 1.1 - 0.04 * (q - h + 2.1), 32)
            cx(S["gold_s"], h + 1.3, h + 6.0, 0, zr, 0.82, 0.0, 32); fin4(h + 0.6, h + 4.2, zr, 0.85, 1.75)
            cx(S["gold_s"], h + 0.4, h + 2.8, 0, zs1 + 0.45, 0.3, 0.0, 12); cx(S["gold_s"], h + 0.4, h + 2.4, 0, zs0 + 0.2, 0.3, 0.0, 12)
            for i in range(6):                                     # torpedo tubes in the stem's face, three a side of the ram
                zq = zr + (1.9 + 0.75 * (i // 2)) * (1 if i % 2 else -1)
                cx(S["iron_s"], h - 0.6, h + 0.75, 0, zq, 0.26, 0.26, 16); cx(S["gold_s"], h + 0.7, h + 0.8, 0, zq, 0.31, 0.31, 16); cx(S["glow_s"], h + 0.8, h + 0.83, 0, zq, 0.17, 0.15, 16)
        elif P["prow"] == "lance":
            crown_spires(5); zg = -0.65
            cx(S["hull3"], h - 7.5, h + 0.9, 0, zg, 1.55, 1.3, 32)
            for q in (h - 7.4, h - 5.2, h - 3.0, h - 0.8, h + 0.75): cx(S["gold_s"], q, q + 0.22, 0, zg, 1.62 - 0.03 * (q - h + 7.4), 1.62 - 0.03 * (q - h + 7.4), 32)
            for q in range(12):
                with xf(S, T3(0, 0, zg) @ Matrix.Rotation(q * math.pi / 6, 4, "X")): bx(S["hull2"], h - 5.0, h - 1.0, -0.09, 0.09, 1.3, 1.72); bx(S["win"], h - 4.6, h - 4.2, -0.05, 0.05, 1.72, 1.735)
            cx(S["iron_s"], h + 0.9, h + 9.6, 0, zg, 0.98, 0.8, 40)
            for q in (2.2, 3.9, 5.6, 7.3, 8.8): cx(S["gold_s"], h + q, h + q + 0.24, 0, zg, 1.06 - 0.022 * q, 1.06 - 0.022 * q, 40)
            for q in range(8):
                with xf(S, T3(0, 0, zg) @ Matrix.Rotation(q * math.pi / 4, 4, "X")): bx(S["trim"], h + 1.1, h + 8.6, -0.04, 0.04, 0.8, 1.2 - 0.02 * q % 1); bx(S["gold"], h + 9.9, h + 11.0, -0.13, 0.13, 1.1, 1.3)
            cx(S["gold_s"], h + 9.6, h + 10.5, 0, zg, 0.9, 1.25, 40); cx(S["dark"], h + 10.5, h + 10.54, 0, zg, 1.12, 1.05, 40); cx(S["glow_s"], h + 10.54, h + 10.62, 0, zg, 0.72, 0.6, 32)
            for q in (3.0, 6.4): cx(S["glow_s"], h + q, h + q + 0.5, 0, zg, 0.93 - 0.02 * q, 0.92 - 0.02 * q, 40)
            for s in (-1, 1):                                      # a swept blade on each side of the gun, on two struts
                with xf(S, T3(0, s * 2.0, 0)):
                    hloft(S["gold"], [(h - 6.0, [(-0.12, -2.3), (0.12, -2.3), (0.12, 1.0), (-0.12, 1.0)]), (h + 1.5, [(-0.09, -1.9), (0.09, -1.9), (0.09, 0.5), (-0.09, 0.5)]), (h + 7.0, [(-0.02, -0.85), (0.02, -0.85), (0.02, -0.5), (-0.02, -0.5)])])
                    for q in range(6): bx(S["hull3"], h - 5.6 + q * 1.1, h - 5.0 + q * 1.1, -0.15, 0.15, -1.7 + 0.1 * q, 0.5 - 0.1 * q)
                for q in (h - 5.2, h - 2.2, h + 0.4): bx(S["trim"], q, q + 0.4, s * 1.2, s * 2.0, zg - 0.25, zg + 0.25)
        elif P["prow"] == "lance2":
            zg = -0.25; RX = lambda deg: T3(0, 0, zg) @ Matrix.Rotation(math.radians(deg), 4, "X")
            # the nave over the gun: a vault down the fore deck, a gold arch every 1.25, blue coil slits between the arches,
            # a buttress and a pinnacle at every arch, brass conduits along its foot
            cx(S["hull3"], h - 10.4, h + 0.2, 0, 1.0, 1.45, 1.45, 40); cx(S["gold_s"], h - 10.6, h - 10.4, 0, 1.0, 1.6, 1.6, 40); cx(S["win"], h - 10.63, h - 10.6, 0, 1.0, 1.0, 1.0, 32)
            for i in range(9):
                x = h - 10.2 + 1.25 * i; cx(S["gold_s"], x, x + 0.18, 0, 1.0, 1.54, 1.54, 40)
                for a in (-52, -26, 0, 26, 52):
                    with xf(S, T3(0, 0, 1.0) @ Matrix.Rotation(math.radians(a), 4, "X")):
                        if i < 8: bx(S["glow"], x + 0.42, x + 1.0, -0.07, 0.07, 1.44, 1.475); bx(S["dark"], x + 0.36, x + 1.06, -0.12, 0.12, 1.43, 1.455)
                for s in (-1, 1):
                    skew(S["trim"], x + 0.09, 0.06, s * 1.3, 1.75, s * 1.62, ztf((x + h) / L) + 0.02, 0.14); spire2(S, x + 0.09, s * 1.62, ztf((x + h) / L), 0.11, 0.42, 0.75)
            for s in (-1, 1): cx(S["brass_s"], h - 10.4, h - 0.6, s * 1.32, 1.42, 0.07, 0.07, 10); cx(S["brass_s"], h - 10.4, h - 0.6, s * 1.47, 1.22, 0.05, 0.05, 10)
            # the great round bow plate with the rose muzzle: gold rim, sixteen lit lancets and sixteen gold spokes, an inner
            # gold collar, the bore and its light, twelve fangs round the rim
            cx(S["hull3"], h - 0.9, h + 0.5, 0, zg, 2.35, 2.35, 64); cx(S["gold_s"], h - 1.0, h - 0.82, 0, zg, 2.48, 2.48, 64); cx(S["gold_s"], h + 0.44, h + 0.7, 0, zg, 2.48, 2.44, 64); cx(S["dark"], h + 0.7, h + 0.73, 0, zg, 2.1, 2.1, 64)
            for q in range(16):
                with xf(S, RX(q * 22.5)):
                    bx(S["win"], h + 0.73, h + 0.76, -0.13, 0.13, 1.3, 1.92)
                    madd(S["win"], [(h + 0.73, -0.13, 1.92), (h + 0.73, 0.13, 1.92), (h + 0.73, 0, 2.06), (h + 0.76, -0.13, 1.92), (h + 0.76, 0.13, 1.92), (h + 0.76, 0, 2.06)], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
                with xf(S, RX(q * 22.5 + 11.25)): bx(S["gold"], h + 0.73, h + 0.84, -0.035, 0.035, 1.14, 2.1); cx(S["gold_s"], h + 0.84, h + 0.9, 0, 1.62, 0.07, 0.07, 8)
            for q in range(12):
                with xf(S, RX(q * 30 + 15)): cx(S["gold_s"], h + 0.5, h + 2.7, 0, 2.3, 0.16, 0.0, 8); cx(S["iron_s"], h + 0.3, h + 0.62, 0, 2.3, 0.21, 0.19, 8)
            cx(S["gold_s"], h + 0.73, h + 1.5, 0, zg, 1.2, 1.02, 48); cx(S["iron_s"], h + 1.5, h + 2.3, 0, zg, 0.98, 0.9, 48)
            for q in (h + 1.62, h + 1.92): cx(S["gold_s"], q, q + 0.12, 0, zg, 1.03, 1.03, 48)
            cx(S["gold_s"], h + 2.3, h + 2.62, 0, zg, 0.92, 1.1, 48); cx(S["dark"], h + 2.62, h + 2.65, 0, zg, 0.98, 0.94, 48); cx(S["glow_s"], h + 2.65, h + 2.72, 0, zg, 0.66, 0.56, 32)
            for q in range(8):
                with xf(S, RX(q * 45)): bx(S["trim"], h + 0.76, h + 2.3, -0.045, 0.045, 0.98, 1.24 - 0.0); bx(S["gold"], h + 2.5, h + 3.0, -0.1, 0.1, 0.98, 1.12)
            # four mandible blades (up, down, port, starboard): rooted in the hull, converging past the muzzle; plates and a
            # lit slit on each
            for a in (0, 90, 180, 270):
                with xf(S, RX(a)):
                    hloft(S["gold"], [(h - 8.0, [(-0.16, 1.2), (0.16, 1.2), (0.16, 2.95), (-0.16, 2.95)]), (h - 1.0, [(-0.13, 2.0), (0.13, 2.0), (0.13, 3.45), (-0.13, 3.45)]), (h + 1.6, [(-0.08, 2.45), (0.08, 2.45), (0.08, 3.1), (-0.08, 3.1)]), (h + 4.2, [(-0.02, 2.05), (0.02, 2.05), (0.02, 2.2), (-0.02, 2.2)])])
                    for q in range(6): bx(S["hull3"], h - 7.4 + q * 1.1, h - 6.7 + q * 1.1, -0.2, 0.2, 1.9 + 0.1 * q, 2.75 + 0.07 * q); bx(S["win"], h - 7.3 + q * 1.1, h - 6.8 + q * 1.1, -0.21, 0.21, 2.25 + 0.085 * q, 2.33 + 0.085 * q)
                    cx(S["gold_s"], h - 8.3, h - 7.9, 0, 2.1, 0.3, 0.3, 12)
            for s in (-1, 1):                                      # sunburst rays round each cheek seal, conduits from the seal to the plate
                xd = X(0.88); wd = wf(0.88)
                for q in range(16):
                    with xf(S, T3(xd, s * (wd + 0.09), -0.7) @ Matrix.Rotation(q * math.pi / 8, 4, "Y")): bx(S["gold"], -0.035, 0.035, -0.02, 0.02, 1.55, 2.35 if q % 2 == 0 else 1.95)
                for zq in (-1.05, 0.55): cx(S["brass_s"], xd + 1.2, h - 0.9, s * (wf(0.94) + 0.12), zq, 0.08, 0.08, 10)
        else:
            crown_spires(5); PR = ((h - 3.0, 0.62, -2.3, 1.05), (h + 3.5, 0.6, -2.0, 0.95), (h + 7.5, 0.42, -1.3, 0.55), (h + 9.6, 0.12, -0.75, -0.05))
            def pr(x):
                for a, b in zip(PR, PR[1:]):
                    if x <= b[0]: u = (x - a[0]) / (b[0] - a[0]); return [lerp(a[i], b[i], u) for i in (1, 2, 3)]
                return list(PR[-1][1:])
            for s in (-1, 1):
                with xf(S, T3(0, s * 1.02, 0)):
                    hloft(S["hull2"], [(x, [(-hw, zb), (hw, zb), (hw, zt), (-hw, zt)]) for (x, hw, zb, zt) in PR])
                    hloft(S["gold"], [(x, [(-hw - 0.05, zt), (hw + 0.05, zt), (hw + 0.05, zt + 0.13), (-hw - 0.05, zt + 0.13)]) for (x, hw, zb, zt) in PR])
                    hloft(S["gold"], [(x, [(-hw - 0.04, zb - 0.1), (hw + 0.04, zb - 0.1), (hw + 0.04, zb + 0.02), (-hw - 0.04, zb + 0.02)]) for (x, hw, zb, zt) in PR])
                    for q in range(10):
                        x = h + 0.2 + q * 0.92; hw, zb, zt = pr(x + 0.2)
                        bx(S["hull3"], x, x + 0.18, -hw - 0.07, hw + 0.07, zb - 0.04, zt + 0.04)
                        if q < 9: hw2, zb2, zt2 = pr(x + 0.7); zm = (zb2 + zt2) / 2; bx(S["win"], x + 0.4, x + 0.72, s * (hw2 - 0.02), s * (hw2 + 0.012), zm + 0.1, zm + 0.26); bx(S["dark"], x + 0.36, x + 0.76, s * (hw2 - 0.02), s * (hw2 + 0.006), zm - 0.35, zm - 0.1); cy(S["iron_s"], x + 0.56, s * hw2, s * (hw2 + 0.3), zm - 0.22, 0.045, 0.04, 8)
                    cx(S["iron_s"], h + 9.2, h + 9.8, 0, -0.4, 0.34, 0.3, 16); cx(S["gold_s"], h + 9.8, h + 12.2, 0, -0.4, 0.3, 0.0, 16)
                    for q in (2, 5): spire2(S, h + q, 0, pr(h + q)[2] + 0.13, 0.14, 0.4, 0.8)
            bx(S["dark"], h - 0.2, h + 0.14, -0.42, 0.42, -2.1, 0.95); bx(S["glow"], h + 0.14, h + 0.2, -0.3, 0.3, -1.5, 0.4)
            for z in (-1.5, -0.55, 0.4): bx(S["gold"], h + 0.14, h + 0.26, -0.42, 0.42, z - 0.05, z + 0.05)
            for x in (h + 2.2, h + 4.6, h + 6.6): bx(S["trim"], x, x + 0.3, -0.5, 0.5, -0.75, -0.45); cy(S["glow_s"], x + 0.15, -0.42, 0.42, -0.6, 0.07, 0.07, 10)
    else:                                                          # "sun": a great sun before the stem, gold wings swept back from it
        with xf(S, T3(h + 0.35, 0, 1.3)):
            cx(S["gold_s"], 0, 0.22, 0, 0, 2.2, 2.2, 64); cx(S["hull3"], 0.22, 0.26, 0, 0, 1.75, 1.75, 64); cx(S["gold_s"], 0.26, 0.5, 0, 0, 0.95, 0.5, 32); cx(S["glow_s"], 0.5, 0.56, 0, 0, 0.36, 0.3, 24)
            for k in range(24):
                with xf(S, Matrix.Rotation(k * math.pi / 12, 4, "X")): madd(S["gold"], [(0.05, -0.2, 2.1), (0.05, 0.2, 2.1), (0.05, 0, 3.5 if k % 2 == 0 else 2.9), (0.2, -0.2, 2.1), (0.2, 0.2, 2.1)], [(0, 1, 2), (3, 2, 4), (0, 2, 3), (1, 4, 2), (0, 3, 4, 1)])
        for s in (-1, 1):
            with xf(S, RZd(90 * s)):
                hloft(S["gold"], [(d, [((-xa if s > 0 else xa), za - th), ((-xb if s > 0 else xb), za - th), ((-xb if s > 0 else xb), za + th), ((-xa if s > 0 else xa), za + th)][::(1 if s > 0 else -1)]) for (d, xa, xb, za, th) in ((0.6, h - 5.6, h - 0.2, 1.8, 0.16), (2.6, h - 6.6, h - 2.4, 2.2, 0.1), (4.6, h - 7.4, h - 5.4, 2.9, 0.04))])
    # ---- the spine: an arcaded tier, great turrets (their own mesh), the cathedral, side towers, small guns, masts ----
    sx0, sx1 = -h + 15.5, h - 10.5
    # the tier's top is 4 mm over 1.72, the height everything on it stands at (the cathedral's stone base, battlements, side
    # towers, small guns). At 1.72 itself the top and all those under sides lay in one plane, just under the hall view's cut
    # (1.73), and flickered in white and dark stripes as the camera moved (the owner, 2026-12-25: "the object lightning when
    # zoom inside the hall is still has shuttle when moving the camera, fix this").
    bx(S["hull2"], sx0, sx1, -1.9, 1.9, 1.0, 1.724)
    for s in (-1, 1): arcade(S, sx0 + 0.15, sx1 - 0.15, s * 1.9, 1.0, 0.72, s, 0.42, "hull2")
    crenel(S, sx0, sx1, -1.9, 1.9, 1.72, 0.3, 0.09, "hull3")
    for i, x in enumerate((sx1 - 1.6, sx1 - 4.6, sx1 - 7.6)): info["turrets"].append([x, 0, 1.74, 1.25, 0, i * 1.9])
    for i, (x, sc_) in enumerate(() if bow == "lance2" else ((sx1 + 2.0, 0.95), (sx1 + 4.4, 0.75))): info["turrets"].append([x, 0, ztf((x + h) / L) - 0.02, sc_, 0, 4 + i])
    cx0, cx1 = sx0 + 0.9, sx1 - 9.6
    bx(S["stone"], cx0 - 0.6, cx1 + 0.6, -1.5, 1.5, 1.72, 2.1); crenel(S, cx0 - 0.6, cx1 + 0.6, -1.5, 1.5, 2.1, 0.3, 0.08)
    NV = P.get("nave", P["citadel"])
    if NV == "twin":
        m = (cx0 + cx1) / 2; nave2(S, cx0, m - 0.9, 0.72, 2.1, 1.7, 0.95, 1.36); nave2(S, m + 0.9, cx1, 0.72, 2.1, 1.7, 0.95, 1.36)
        if P.get("mid", True): spire2(S, m, 0, 2.1, 0.55, 3.2, 4.2)
        else:                                                      # a low crossing where the great spire stood: a round lantern under a small gold dome
            cz(S["stone_s"], m, 0, 2.1, 3.5, 0.8, 0.8, 24); cz(S["gold_s"], m, 0, 3.46, 3.58, 0.88, 0.88, 24); orb(S["gold_s"], m, 0, 3.56, 0.78, 0.7, 24)
            for q in range(8):
                with xf(S, T3(m, 0, 0) @ RZd(q * 45)): bx(S["win"], 0.78, 0.81, -0.12, 0.12, 2.4, 3.3)
    else: nave2(S, cx0, cx1, 0.76, 2.1, 1.8, 1.0, 1.38)
    ns = 4 if NV != "twin" else 6
    for i in range(ns):
        x = cx0 + (i + 0.5) * (cx1 - cx0) / ns
        if NV == "twin" and abs(x - (cx0 + cx1) / 2) < 1.5: continue
        spire2(S, x, 0, 4.7, 0.27 + 0.05 * (i % 2), 1.5 + 0.5 * (i % 2), 2.2 + 0.5 * (i % 2))
    for k in range(int((sx1 - sx0) / 2.1)):
        x = sx0 + 0.6 + k * 2.1
        for s in (-1, 1):
            spire2(S, x, s * 1.72, 1.72, 0.13, 0.55, 0.8)
            turret(S, x + 1.05, s * 1.68, 1.72, 0.3, 2, 90 * s, hull="hull3")
            if k % 3 == 1: cz(S["iron_s"], x + 0.5, s * 1.3, 2.1, 3.3, 0.018, 0.008, 6); orb(S["red" if s > 0 else "green"], x + 0.5, s * 1.3, 3.32, 0.04, 1.0, 8)
    # ---- the citadel at the stern ----
    c0, c1 = -h + 3.6, -h + 15.0; cm = (c0 + c1) / 2
    ST = P.get("stern", P["citadel"]); TW = P.get("towers")
    if ST == "ziggurat":
        tiers = ((c0, c1, 2.5, 1.0, 2.6), (c0 + 1.0, c1 - 1.2, 2.0, 2.6, 4.4), (c0 + 2.0, c1 - 2.4, 1.5, 4.4, 6.6), (c0 + 3.2, c1 - 4.0, 1.05, 6.6, 9.6))
        for i, (xa, xb, hw, za, zb) in enumerate(tiers): tier(S, xa, xb, hw, za, zb, 0.5 if i < 3 else 0.42, True, 0.2 if i < 3 else 0.0)
        xa, xb = tiers[3][0], tiers[3][1]
        cx(S["gold_s"], xb, xb + 0.09, 0, 8.4, 0.82, seg=64); cx(S["win"], xb + 0.09, xb + 0.11, 0, 8.4, 0.68, seg=64)
        for k in range(12):
            with xf(S, T3(xb + 0.12, 0, 8.4) @ Matrix.Rotation(k * math.pi / 12, 4, "X")): bx(S["gold"], -0.01, 0.012, -0.68, 0.68, -0.018, 0.018)
        for s in (-1, 1):
            spire2(S, xb - 0.5, s * 1.0, 9.7, 0.36, 2.2, 3.4); spire2(S, xa + 0.5, s * 1.0, 9.7, 0.28, 1.3, 2.0)
            for x in (xa + 0.8, (xa + xb) / 2, xb - 0.8): bx(S["banner"], x - 0.3, x + 0.3, s * 1.55, s * 1.565, 5.0, 6.3); bx(S["gold"], x - 0.33, x + 0.33, s * 1.55, s * 1.57, 6.26, 6.33); madd(S["banner"], [(x - 0.3, s * 1.55, 5.0), (x + 0.3, s * 1.55, 5.0), (x, s * 1.55, 4.7), (x - 0.3, s * 1.565, 5.0), (x + 0.3, s * 1.565, 5.0), (x, s * 1.565, 4.7)], [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)])
        xm = (xa + xb) / 2
        cz(S["stone_s"], xm, 0, 9.7, 10.25, 0.95, 0.95, 32); cz(S["gold_s"], xm, 0, 10.2, 10.3, 1.0, 1.0, 32); orb(S["gold_s"], xm, 0, 10.26, 0.92, 1.0, 32)
        for k in range(12):
            with xf(S, T3(xm, 0, 0) @ RZd(k * 30)): cz(S["stone_s"], 0.95, 0, 9.7, 10.2, 0.05, 0.05, 6)
        cz(S["iron_s"], xm, 0, 11.1, 12.3, 0.07, 0.04, 8); info["radars"].append([xm, 0, 12.3, 1.1]); top = 15.4
    elif ST == "twin":
        dm = P.get("dome") == "basilica"; to = 2.0 if dm else 2.6; t2 = 0.5 if dm else 0.8    # v5: the towers stand 1.2 further apart, so design C's dome fits between them at 93%
        tier(S, c0, c1, 2.7, 1.0, 2.8, 0.5, True, 0.22, sink=0.3); tier(S, c0 + t2, c1 - t2, 2.2, 2.8, 4.8, 0.5, True, 0.2)
        for xt in (c0 + to, c1 - to):                              # two great towers, a bridge between them
            for i, (hw, za, zb) in enumerate(((1.5, 4.8, 7.4), (1.2, 7.4, 10.0), (0.9, 10.0, 12.4))[:2 if TW == "low" else 3]): tier(S, xt - hw, xt + hw, hw, za, zb, 0.42, True, 0.16 if i < 2 else 0.0, i < 2)
            if TW == "low": spire2(S, xt, 0, 10.1, 0.7, 1.0, 3.0)
            else: spire2(S, xt, 0, 12.5, 0.62, 1.6, 4.4)
            for s in (-1, 1): bx(S["banner"], xt - 0.35, xt + 0.35, s * 1.53, s * 1.545, 5.4, 7.0); bx(S["gold"], xt - 0.38, xt + 0.38, s * 1.53, s * 1.55, 6.96, 7.04)
        if dm and TW == "low": basilica_dome(S, cm, 4.8, 0.93); cz(S["iron_s"], c1 - 0.6, 0, 4.8, 6.2, 0.07, 0.04, 8); info["radars"].append([c1 - 0.6, 0, 6.2, 1.0]); top = 15.6
        elif dm and not P.get("bridge", True):                     # v9 (the owner, 2026-12-24: "remove the bridge"): no bridge between the towers; the dome keeps its whole spire, the radar stands on a mast abaft the citadel
            basilica_dome(S, cm, 4.8, 0.93); cz(S["iron_s"], -h + 2.7, 0, 1.0, 5.0, 0.07, 0.04, 8); info["radars"].append([-h + 2.7, 0, 5.0, 1.0]); top = 19.4
        elif dm:
            bx(S["stone"], c0 + 2.8, c1 - 2.8, -0.55, 0.55, 11.5, 12.3)
            for s in (-1, 1): arcade(S, c0 + 2.9, c1 - 2.9, s * 0.55, 11.5, 0.8, s, 0.42)
            crenel(S, c0 + 2.8, c1 - 2.8, -0.55, 0.55, 12.3); barxz(S["trim"], c0 + 3.2, 10.2, c0 + 4.5, 11.5, -0.55, 0.55, 0.14); barxz(S["trim"], c1 - 4.5, 11.5, c1 - 3.2, 10.2, -0.55, 0.55, 0.14)
            basilica_dome(S, cm, 4.8, 0.93, (0.6, 1.2)); cz(S["iron_s"], cm, 0, 12.4, 13.4, 0.07, 0.04, 8); info["radars"].append([cm, 0, 13.4, 1.2]); top = 19.4
        if not dm: bx(S["stone"], c0 + 4.0, c1 - 4.0, -0.7, 0.7, 7.6, 8.6)
        for s in (-1, 1):
            if not dm: arcade(S, c0 + 4.1, c1 - 4.1, s * 0.7, 7.6, 1.0, s, 0.42)
        if not dm: crenel(S, c0 + 4.0, c1 - 4.0, -0.7, 0.7, 8.6); barxz(S["trim"], c0 + 4.0, 6.2, cm, 7.6, -0.7, 0.7, 0.14); barxz(S["trim"], cm, 7.6, c1 - 4.0, 6.2, -0.7, 0.7, 0.14)
        if not dm: cz(S["stone_s"], cm, 0, 4.8, 5.6, 1.3, 1.3, 32); orb(S["gold_s"], cm, 0, 5.6, 1.2, 0.8, 32); cz(S["iron_s"], cm, 0, 8.7, 9.9, 0.07, 0.04, 8); info["radars"].append([cm, 0, 9.9, 1.2]); top = 19.4
    else:                                                          # "basilica": a great dome on a columned drum, four corner towers, a transept
        tier(S, c0, c1, 2.8, 1.0, 2.8, 0.5, True, 0.24); tier(S, c0 + 1.0, c1 - 1.0, 2.2, 2.8, 4.6, 0.5, True, 0.0)
        bx(S["stone"], cm - 1.2, cm + 1.2, -3.3, 3.3, 2.8, 4.4)
        for (xe, s) in ((cm + 1.2, 1), (cm - 1.2, -1)): arcade_end(S, xe, -3.2, 3.2, 2.8, 1.6, s, 0.5)
        crenel(S, cm - 1.2, cm + 1.2, -3.3, 3.3, 4.4)
        cz(S["stone_s"], cm, 0, 4.6, 6.6, 2.1, 2.1, 48); cz(S["gold_s"], cm, 0, 6.56, 6.72, 2.2, 2.2, 48); cz(S["gold_s"], cm, 0, 4.6, 4.72, 2.2, 2.2, 48)
        for k in range(24):
            with xf(S, T3(cm, 0, 0) @ RZd(k * 15)): cz(S["stone_s"], 2.14, 0, 4.72, 6.56, 0.09, 0.08, 8); bx(S["win"], 2.08, 2.11, 0.14, 0.42, 5.0, 6.3)
        orb(S["gold_s"], cm, 0, 6.7, 2.05, 1.0, 48)
        for k in range(16):
            with xf(S, T3(cm, 0, 6.7) @ RZd(k * 22.5)): barxz(S["trim"], 2.06, 0, 0.3, 2.04, -0.03, 0.03, 0.05)
        cz(S["stone_s"], cm, 0, 8.7, 9.3, 0.4, 0.4, 16); spire2(S, cm, 0, 9.3, 0.3, 0.8, 2.4)
        for sx in (c0 + 1.6, c1 - 1.6):
            for s in (-1, 1): spire2(S, sx, s * 1.7, 4.7, 0.42, 2.6, 3.6); bx(S["banner"], sx - 0.3, sx + 0.3, s * 2.25, s * 2.265, 3.2, 4.3); bx(S["gold"], sx - 0.33, sx + 0.33, s * 2.25, s * 2.27, 4.26, 4.33)
        for s in (-1, 1): spire2(S, cm, s * 3.1, 4.5, 0.3, 1.4, 2.2)
        cz(S["iron_s"], c1 - 0.8, 0, 4.7, 6.2, 0.07, 0.04, 8); info["radars"].append([c1 - 0.8, 0, 6.2, 1.2]); top = 14.6
    # ---- the keel: a deep fin with frames, a hanging chapel with its arcade, towers hanging under it ----
    hloft(S["hull2"], [(x, [(-w, -2.0), (w, -2.0), (w * 0.5, zb), (-w * 0.5, zb)]) for (x, w, zb) in ((-h + 10, 0.25, -2.8), (-h + 14, 0.55, -4.2), (h - 18, 0.55, -4.2), (h - 13, 0.25, -3.8))])
    for k in range(int((L - 34) / 1.6)):
        x = -h + 14.5 + k * 1.6; bx(S["hull3"], x, x + 0.14, -0.62, 0.62, -4.26, -2.4); bx(S["gold"], x, x + 0.14, -0.6, 0.6, -4.32, -4.24)
    k0, k1 = -7.0, 2.0
    bx(S["hull2"], k0, k1, -0.85, 0.85, -5.4, -4.2)
    with xf(S, Matrix.Scale(-1, 4, (0, 0, 1)) @ T3(0, 0, 4.2)):
        for s in (-1, 1): arcade(S, k0 + 0.1, k1 - 0.1, s * 0.85, 0.0, 1.2, s, 0.45, "hull2")
    bx(S["gold"], k0 - 0.06, k1 + 0.06, -0.91, 0.91, -5.48, -5.4)
    for (x, hh) in ((k0 - 3.5, 1.5), ((k0 + k1) / 2, 2.4), (k1 + 3.5, 1.5)): spire2(S, x, 0, -4.2 if abs(x - (k0 + k1) / 2) > 1 else -5.48, 0.26, 0.6, hh, d=-1, wall="hull_s")
    for x in (k0 + 1.2, k1 - 1.2):
        for s in (-1, 1): spire2(S, x, s * 0.7, -5.48, 0.13, 0.3, 0.8, d=-1, wall="hull_s")
    if P["prow"] == "sun":                                         # the lantern under the keel
        with xf(S, T3(h - 15.5, 0, -4.2)):
            cz(S["gold_s"], 0, 0, -0.5, 0, 0.3, 0.6, 24); orb(S["glow_s"], 0, 0, -1.3, 0.75, 1.0, 32)
            for q in range(4):
                with xf(S, T3(0, 0, -1.3) @ Matrix.Rotation(math.pi / 2, 4, "X") @ Matrix.Rotation(q * math.pi / 4, 4, "Y")): htorus(S["gold_s"], 0.83, 0.035, 48, 6)
    # ---- wings ----
    if P["wings"] == "battery":
        for s in (-1, 1):
            secs = []
            for i in range(9):
                u = i / 8; d = lerp(W - 0.2, W + 4.6, u); xa = lerp(-6.5, -5.4, u); xb = lerp(3.5, -0.5, u); zt = lerp(0.9, 0.55, u); zb = lerp(-1.5, -0.5, u)
                ring = [(xa, zb), (xb - 0.5, zb), (xb, (zt + zb) / 2), (xb - 0.5, zt), (xa, zt)]; secs.append((d, [(-px if s > 0 else px, pz) for (px, pz) in (ring if s > 0 else ring[::-1])]))
            with xf(S, RZd(90 * s)): hloft(S["hull2"], secs)
            ty = s * (W + 4.9)
            bx(S["hull3"], -6.2, -0.2, ty - 0.7, ty + 0.7, -0.8, 0.9); bx(S["gold"], -6.26, -0.14, ty - 0.75, ty + 0.75, 0.88, 0.97); bx(S["gold"], -6.26, -0.14, ty - 0.75, ty + 0.75, -0.87, -0.8)
            arcade(S, -6.1, -0.3, ty + s * 0.7, -0.8, 1.68, s, 0.46, "hull3")
            spire2(S, -5.4, ty, 0.97, 0.36, 1.6, 2.6); spire2(S, -1.0, ty, 0.97, 0.3, 1.2, 2.0); spire2(S, -3.2, ty, -0.87, 0.34, 0.8, 2.2, d=-1, wall="hull_s")
            for i, (x, yy) in enumerate(((-3.2, s * (W + 1.5)), (-3.2, s * (W + 3.2)))): info["turrets"].append([x, yy, 0.82 - 0.1 * i, 0.85, 0, 7 + i + (2 if s > 0 else 0)])
            info["lights"].append([-3.2, s * (W + 5.6), 0.2, 1 if s > 0 else 0])
    elif P["wings"] == "swept":
        for s in (-1, 1):
            with xf(S, RZd(90 * s)):
                hloft(S["gold"], [(d, [((-xa if s > 0 else xa), za - th), ((-xb if s > 0 else xb), za - th), ((-xb if s > 0 else xb), za + th), ((-xa if s > 0 else xa), za + th)][::(1 if s > 0 else -1)]) for (d, xa, xb, za, th) in ((W - 0.3, -h + 2.0, -h + 13.0, 0.2, 0.3), (W + 3.0, -h + 0.5, -h + 8.0, 0.9, 0.2), (W + 6.4, -h - 1.6, -h + 2.4, 2.0, 0.07))])
            for i in range(3): spire2(S, -h + 8.5 - 2.4 * i, s * (W + 1.0 + 1.5 * i), 0.5 + 0.38 * i, 0.22, 0.8, 1.4)
            info["lights"].append([-h + 0.5, s * (W + 6.2), 2.1, 1 if s > 0 else 0])
    if not P["wings"]: info["lights"] += [[0, W + 0.9, -0.3, 1], [0, -W - 0.9, -0.3, 0]]
    # ---- the stern: a ribbed, flared engine block, the bells standing out of it, vanes ----
    e0 = -h - 2.0
    hloft(S["hull2"], [(x, [(-hw, zb), (hw, zb), (hw + 0.25, (zb + zt) / 2), (hw, zt), (-hw, zt), (-hw - 0.25, (zb + zt) / 2)]) for (x, hw, zb, zt) in ((-h + 2.0, 2.7, -2.2, 1.0), (-h + 0.8, 3.3, -2.7, 1.5), (e0, 3.5, -2.9, 1.7))])
    for q in range(5):
        xg = e0 + 0.1 + q * 0.62; hw = 3.55 - 0.04 * q; bx(S["hull3"], xg, xg + 0.16, -hw - 0.3, hw + 0.3, -2.98, 1.78)
    for xg in (-h + 0.8, e0): bx(S["gold"], xg - 0.08, xg + 0.08, -3.85, 3.85, -3.02, 1.82)
    for s in (-1, 1):
        for q in range(4): cy(S["brass_s"], e0 + 0.5 + q * 0.6, s * 3.5, s * 3.95, 1.2, 0.1, 0.1, 8); bx(S["dark"], e0 + 0.3 + q * 0.6, e0 + 0.6 + q * 0.6, s * 3.76, s * 3.82, -1.9, -0.4)
    if P["noz"] == "ring7": noz = [(0, -0.6, 1.2)] + [(1.25 * 1.8 * math.cos(math.radians(a)), -0.6 + 1.25 * 1.5 * math.sin(math.radians(a)), 0.6) for a in (0, 60, 120, 180, 240, 300)]
    elif P["noz"] == "big3": noz = [(0, -0.3, 1.35), (-2.25, -0.9, 0.95), (2.25, -0.9, 0.95), (-1.5, 0.95, 0.5), (1.5, 0.95, 0.5), (-0.8, -2.2, 0.45), (0.8, -2.2, 0.45)]
    else: noz = [(k * 1.4, -0.6, 0.62 if k else 0.95) for k in (-2, -1, 0, 1, 2)] + [(-1.9, 0.9, 0.4), (1.9, 0.9, 0.4)]
    bx(S["dark"], e0 - 0.12, e0, -3.3, 3.3, -2.8, 1.6)
    engines2(S, e0 + 0.2, noz)
    for sz in (1, -1)[:P["vanes"] // 2]:
        hloft(S["hull2"], [(x, [(-0.12, zc - 0.02), (0.12, zc - 0.02), (0.05, zc + sz * hh), (-0.05, zc + sz * hh)]) for (x, zc, hh) in ((e0 - 0.2, 1.7 if sz > 0 else -2.9, 3.2), (-h + 0.6, 1.5 if sz > 0 else -2.7, 2.4), (-h + 3.2, 1.0 if sz > 0 else -2.2, 0.2))])
        bx(S["gold"], e0 - 0.3, e0 - 0.1, -0.14, 0.14, (1.7 if sz > 0 else -6.1), (4.9 if sz > 0 else -2.9)); info["lights"].append([e0 - 0.2, 0, (5.0 if sz > 0 else -6.2), 2])
    if P["vanes"] >= 4:
        for s in (-1, 1):
            with xf(S, RZd(90 * s)):
                hloft(S["hull2"], [(d, [((-xa if s > 0 else xa), -0.5 - th), ((-xb if s > 0 else xb), -0.5 - th), ((-xb if s > 0 else xb), -0.5 + th), ((-xa if s > 0 else xa), -0.5 + th)][::(1 if s > 0 else -1)]) for (d, xa, xb, th) in ((3.3, e0 - 0.2, -h + 2.6, 0.22), (5.2, e0 - 0.6, -h + 0.8, 0.14), (7.4, e0 - 1.0, -h - 1.4, 0.05))])
            bx(S["gold"], e0 - 0.3, -h + 2.5, s * 3.3, s * 3.45, -0.76, -0.24); info["lights"].append([e0 - 0.9, s * 7.3, -0.5, 1 if s > 0 else 0])
    if P.get("deco"): adorn(S, P, X, wf, ztf, zbf, info, h, e0)
    if P.get("deco2"): adorn2(S, P, X, wf, ztf, zbf, info, h, e0)
    info.update({"length": L + 2.1 + P.get("nose", 3.4), "glow": [(e0 - 2.5, 0, -0.6)], "top": top, "bottom": 8.4, "frame": L + 14, "lift": 3.0, "nozzles": [[e0 + 0.2 - 2.44 * r, y, z, 0.9 * r] for (y, z, r) in noz]})
    return info

def build_ship2(kind, night, loc, turn_deg, shadow=False):
    """The ship under one root. The turret and radar prototypes are built once at the origin (kept for the export) and
    stood at each place as linked copies for a Blender picture."""
    S = materials2(kind, night, "ms"); T = materials2(kind, night, "tur"); R = materials2(kind, night, "rad")
    info = warship(S, PARAMS[kind]); turret_proto(T); radar_proto(R)
    root = bpy.data.objects.new("mothership-" + kind, None); bpy.context.scene.collection.objects.link(root); objs = [root]; tris = 0; protos = {"turret": [], "radar": []}
    for D, pk in ((S, None), (T, "turret"), (R, "radar")):
        for k, m in D.items():
            if not len(m.bm.faces): m.bm.free(); continue
            bmesh.ops.recalc_face_normals(m.bm, faces=m.bm.faces[:]); n = sum(len(f.verts) - 2 for f in m.bm.faces)
            o = m.done(root); o.visible_shadow = shadow
            if k.endswith("_s"): o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
            if pk is None: objs.append(o); tris += n
            else:
                protos[pk].append(o); o.hide_render = True; places = info["turrets"] if pk == "turret" else info["radars"]; tris += n * len(places)
                for pl in places:
                    c = bpy.data.objects.new(o.name + "-c", o.data); bpy.context.scene.collection.objects.link(c); c.parent = root; c.visible_shadow = shadow
                    c.matrix_local = Matrix.Translation(pl[:3]) @ Matrix.Rotation(math.radians(pl[4]) if pk == "turret" else 0.6, 4, "Z") @ Matrix.Scale(pl[3], 4); objs.append(c); info.setdefault("copies", []).append(c)
    root.location = loc; root.rotation_euler = (0, 0, math.radians(turn_deg)); info["triangles"] = tris; info["protos"] = protos
    for pk in protos:
        for o in protos[pk]: objs.append(o)
    return objs, info

# v9 (the owner, 2026-12-24: "B. Short ship, 55.5", "remove the bridge and add more decoration to the hull and body of the
# ship"): W = V (the short ship) with no bridge between the two stern towers and the decoration of adorn2() on top of adorn().
PARAMS["W"] = dict(PARAMS["V"], bridge=False, deco2=True); SCHEME["W"] = SCHEME["G"]

def rose(S, x, y, z, r, axis, s):
    """A rose window: a gold rim, a dark field, a lit eye, eight gold spokes. axis "y": it faces s * y; "x": it faces s * x."""
    if axis == "y":
        cy(S["gold_s"], x, y, y + s * 0.05, z, r, r, 32); cy(S["dark"], x, y + s * 0.05, y + s * 0.058, z, 0.84 * r, 0.84 * r, 32); cy(S["win"], x, y + s * 0.058, y + s * 0.07, z, 0.74 * r, 0.74 * r, 32); cy(S["gold_s"], x, y + s * 0.07, y + s * 0.1, z, 0.2 * r, 0.14 * r, 16)
        for q in range(4):
            with xf(S, T3(x, y + s * 0.078, z) @ Matrix.Rotation(q * math.pi / 4, 4, "Y")): bx(S["gold"], -0.035 * r, 0.035 * r, -0.012, 0.012, -0.8 * r, 0.8 * r)
    else:
        cx(S["gold_s"], x, x + s * 0.05, y, z, r, r, 32); cx(S["dark"], x + s * 0.05, x + s * 0.058, y, z, 0.84 * r, 0.84 * r, 32); cx(S["win"], x + s * 0.058, x + s * 0.07, y, z, 0.74 * r, 0.74 * r, 32); cx(S["gold_s"], x + s * 0.07, x + s * 0.1, y, z, 0.2 * r, 0.14 * r, 16)
        for q in range(4):
            with xf(S, T3(x + s * 0.078, y, z) @ Matrix.Rotation(q * math.pi / 4, 4, "X")): bx(S["gold"], -0.012, 0.012, -0.035 * r, 0.035 * r, -0.8 * r, 0.8 * r)

def adorn2(S, P, X, wf, ztf, zbf, info, h, e0):
    L, W = P["L"], P["W"]; N = int(L * 3); b0 = -0.7; g0, g1 = P["guns"]
    cnt = {"keel_spikes": 0, "keel_spires": 0, "keel_lanterns": 0, "belly_lancets": 0, "roses": 0, "great_banners": 0, "pendants": 0, "buttresses": 0, "tower_roses": 0, "statues2": 0, "finials": 0}
    # ---- the hull, the keel: a gold keel bar from stern to bow, a gold spike under every third frame, a hanging spire and a
    # great lantern in turn under every sixth ----
    for k in range(int(0.06 * N), int(0.80 * N)):
        t = (k + 0.5) / N; zb = zbf(t); x0, x1 = X(k / N), X((k + 1) / N); xc = (x0 + x1) / 2
        bx(S["gold"], x0, x1, -0.09, 0.09, zb - 0.07, zb + 0.02)
        if k % 3 == 0: cz(S["gold_s"], xc, 0, zb - 0.62, zb - 0.07, 0.0, 0.085, 8); orb(S["gold_s"], xc, 0, zb - 0.07, 0.1, 1.0, 8); cnt["keel_spikes"] += 1
        if k % 12 == 1: spire2(S, xc, 0, zb - 0.05, 0.2, 0.6, 1.1, -1); cnt["keel_spires"] += 1
        if k % 12 == 7: lantern(S, xc, 0, zb - 0.07, 0.2, 0.6); cnt["keel_lanterns"] += 1
    # ---- the hull, the belly's lower face: a lit lancet in a gold frame between the ribs ----
    for k in range(int(0.08 * N), int(0.88 * N)):
        if k % 2 or k % 6 == 3: continue
        t = (k + 0.5) / N; w = wf(t); zb = zbf(t); zc = zb + 0.62 * (b0 - zb); zl = zb + 0.10 * (b0 - zb); xc = X(t)
        at = lambda u: (lerp(0.82 * w, 0.30 * w, u), lerp(zc, zl, u))
        for s in (-1, 1):
            (ya, za), (yb, zb2) = at(0.16), at(0.84); skew(S["gold"], xc, 0.085, s * ya, za - 0.03, s * yb, zb2 - 0.03, 0.03)
            (ya, za), (yb, zb2) = at(0.2), at(0.8); skew(S["win"], xc, 0.05, s * ya, za - 0.048, s * yb, zb2 - 0.048, 0.02); cnt["belly_lancets"] += 1
    # ---- the hull, the belly's upper face: a rose window laid on the slope at every sixth frame ----
    for k in range(int(0.08 * N), int(0.88 * N)):
        if k % 6 or k % 8 == 4: continue
        t = (k + 0.5) / N; w = wf(t); zb = zbf(t); zc = zb + 0.62 * (b0 - zb); xc = X(t); a = math.atan2(0.18 * w, b0 - zc)
        for s in (-1, 1):
            with xf(S, T3(xc, s * 0.905 * w, (b0 + zc) / 2 - 0.03) @ Matrix.Rotation(-s * a, 4, "X")):
                cy(S["gold_s"], 0, 0, s * 0.06, 0, 0.27, 0.27, 24); cy(S["dark"], 0, s * 0.06, s * 0.068, 0, 0.22, 0.22, 24); cy(S["win"], 0, s * 0.068, s * 0.08, 0, 0.12, 0.12, 16)
                for q in range(4):
                    with xf(S, T3(xc, s * 0.905 * w, (b0 + zc) / 2 - 0.03) @ Matrix.Rotation(-s * a, 4, "X") @ T3(0, s * 0.074, 0) @ Matrix.Rotation(q * math.pi / 4, 4, "Y")): bx(S["gold"], -0.012, 0.012, -0.008, 0.008, -0.22, 0.22)
            cnt["roses"] += 1
    # ---- the hull, the gun decks: a gold pendant under the lower deck's edge at every frame, a great banner under every
    # second lantern ----
    gb = 0
    for k in range(N):
        t = (k + 0.5) / N
        if not g0 < t < g1: continue
        xc = (X(k / N) + X((k + 1) / N)) / 2; w = min(wf(k / N), wf((k + 1) / N))
        for s in (-1, 1): cz(S["gold_s"], xc, s * (w + 0.5), -0.86, -0.62, 0.0, 0.04, 6); cnt["pendants"] += 1
        if k % 8 == 5:
            gb += 1
            if gb % 2:
                for s in (-1, 1): pennon(S, xc, s * (w + 0.35), -0.66, 1.2, 2.9, "roof" if (gb // 2) % 2 else "banner"); cnt["great_banners"] += 1
    # ---- the body, the citadel: flying buttresses with pinnacles from the second storey up to both towers, a rose window on
    # each face of each tower's top storey, a row of gold figures on the first storey's parapet ----
    c0, c1 = -h + 3.6, -h + 15.0
    for xt in (c0 + 2.0, c1 - 2.0):
        for dx in (-0.85, 0.85):
            for s in (-1, 1): skew(S["trim"], xt + dx, 0.06, s * 2.1, 4.84, s * 1.5, 6.9, 0.16); bx(S["gold"], xt + dx - 0.07, xt + dx + 0.07, s * 1.5, s * 1.56, 7.0, 7.12); spire2(S, xt + dx, s * 2.1, 4.8, 0.1, 0.5, 0.8); cnt["buttresses"] += 1
        for s in (-1, 1): rose(S, xt, s * 0.93, 11.25, 0.52, "y", s); rose(S, xt + s * 0.93, 0, 11.25, 0.52, "x", s); cnt["tower_roses"] += 2
    n = int((c1 - c0 - 1.8) / 1.4)
    for i in range(n + 1):
        x = c0 + 0.9 + i * (c1 - c0 - 1.8) / n
        for s in (-1, 1): statue(S, x, s * 2.53, 2.8, 1.4, 90 * s); cnt["statues2"] += 1
    # ---- the body, the cathedral: gold finials along the roof ridge between the spires ----
    sx0, sx1 = -h + 15.5, h - 10.5; cx0, cx1 = sx0 + 0.9, sx1 - 9.6; NV = P.get("nave", P["citadel"]); ns = 4 if NV != "twin" else 6; zr = 2.1 + 1.8 + 1.0 if NV != "twin" else 2.1 + 1.7 + 0.95
    sp = [cx0 + (i + 0.5) * (cx1 - cx0) / ns for i in range(ns)]
    for i in range(int((cx1 - cx0 - 0.6) / 0.4) + 1):
        x = cx0 + 0.3 + i * 0.4
        if min(abs(x - q) for q in sp) < 0.55: continue
        cz(S["gold_s"], x, 0, zr - 0.04, zr + 0.42, 0.05, 0.0, 6); orb(S["gold_s"], x, 0, zr + 0.14, 0.055, 1.0, 8); cnt["finials"] += 1
    info["deco2"] = cnt
